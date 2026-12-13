from __future__ import annotations

import json
import os
import signal
import secrets
import subprocess
import sys
import time
import threading
from pathlib import Path
from typing import Any

from . import store


def process_identity(pid: int | None) -> str | None:
    if not pid or pid < 1:
        return None
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            class FILETIME(ctypes.Structure):
                _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            filetime_ref = ctypes.POINTER(FILETIME)
            kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, filetime_ref, filetime_ref, filetime_ref, filetime_ref]
            kernel.GetProcessTimes.restype = wintypes.BOOL
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel.CloseHandle.restype = wintypes.BOOL
            handle = kernel.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
            if not handle: return None
            try:
                created, exited, kernel_time, user_time = FILETIME(), FILETIME(), FILETIME(), FILETIME()
                if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel_time), ctypes.byref(user_time)):
                    return None
                stamp = (int(created.high) << 32) | int(created.low)
                return f"win:{stamp}"
            finally:
                kernel.CloseHandle(handle)
        except (OSError, AttributeError):
            return None
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        tail = raw.rsplit(")", 1)[1].strip().split()
        return f"proc:{tail[19]}"
    except (OSError, IndexError):
        return None


def _pid_alive(pid: int | None, identity: str | None = None) -> bool:
    if not pid or pid < 1:
        return False
    if os.name == "nt":
        try:
            import _winapi
            handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
            try:
                alive = _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
            finally:
                _winapi.CloseHandle(handle)
            if alive and identity:
                current = process_identity(pid)
                return current is None or current == identity
            return alive
        except PermissionError:
            return True
        except OSError:
            return False
    try:
        os.kill(pid, 0)
        if identity:
            current = process_identity(pid)
            return current is None or current == identity
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _launch(root: Path, task_id: str, token: str, worker_module: str | None = None) -> dict[str, Any]:
    directory = store.task_dir(root, task_id)
    log_path = directory / "worker.log"
    env = os.environ.copy()
    package_root = str(Path(__file__).resolve().parents[2])
    env["PYTHONPATH"] = package_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    if worker_module == "long_task_fixture_worker":
        env["PYTHONPATH"] = str(Path(package_root) / "tests") + os.pathsep + env["PYTHONPATH"]
    env["FIOLA_LONG_TASK_ROOT"] = str(root.resolve())
    command = [sys.executable, "-m", worker_module or "fiola.long_tasks.worker", "--root", str(root.resolve()), "--task-id", task_id, "--token", token]
    flags = 0
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    else:
        kwargs["start_new_session"] = True
    try:
        with log_path.open("ab", buffering=0) as log:
            process = subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                       stdout=log, stderr=subprocess.STDOUT, close_fds=True,
                                       creationflags=flags, **kwargs)
        # The MCP process deliberately does not supervise this detached child. Its real
        # lifecycle is recorded by the worker heartbeat/PID in SQLite. Reap POSIX children;
        # on Windows release the detached process handle without claiming its real exit code.
        if os.name == "nt":
            process.returncode = 0
        else:
            threading.Thread(target=process.wait, name=f"fiola-reaper-{task_id}", daemon=True).start()
    except OSError as exc:
        store.update(root, task_id, status="failed", error_json={"type": type(exc).__name__, "message": str(exc)})
        store.emit(root, task_id, "worker_start_failed", "Could not start detached Fiola task worker", level="error",
                   data={"error_type": type(exc).__name__, "error": str(exc)})
        raise
    store.emit(root, task_id, "worker_dispatched", "Detached Fiola task worker dispatched", data={"worker_pid": process.pid})
    return {"task_id": task_id, "status": "starting", "worker_pid": process.pid,
            "status_tool": "long_task_status", "progress_tool": "long_task_progress", "result_tool": "long_task_result"}


def start(root: Path, request: str, options: dict[str, Any], _worker_module: str | None = None) -> dict[str, Any]:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError("Project root must be an existing directory")
    if not request.strip() or len(request) > 30000:
        raise ValueError("Task request must contain 1 to 30000 characters")
    if options.get("writable"):
        if options.get("write_scope") not in {"frontend-only", "backend-only", "admin-only", "full"}:
            raise ValueError("Writable tasks require an explicit write_scope")
        if options["write_scope"] != "full" and not options.get("write_paths"):
            raise ValueError("Restricted writable tasks require explicit write_paths")
        if options.get("write_paths") and options.get("max_parallel", 1) != 1:
            raise ValueError("Long task implementation uses one writer; max_parallel must be 1")
    if options.get("provider", "codex") not in {"codex", "claude", "antigravity"}:
        raise ValueError("Unsupported agent provider")
    if options.get("timeout", 900) < 30 or options.get("timeout", 900) > 1800:
        raise ValueError("Per-stage timeout must be between 30 and 1800 seconds")
    if options.get("codex_windows_sandbox") not in {None, "mxc"}:
        raise ValueError("Unsupported Codex Windows sandbox override")
    stored_options = dict(options)
    if _worker_module:
        # Private test injection; MCP schemas cannot select a worker module.
        stored_options["_worker_module"] = _worker_module
    task_id = store.create(root, request, stored_options)
    token = secrets.token_hex(16)
    store.update(root, task_id, worker_token=token)
    try:
        return _launch(root, task_id, token, _worker_module)
    except OSError:
        return {"task_id": task_id, "status": "failed", "error": store.get(root, task_id)["error"]}


def _refresh_activity(root: Path, task: dict[str, Any]) -> dict[str, Any]:
    status = task["status"]
    if status not in store.ACTIVE:
        return task
    worker_alive = _pid_alive(task.get("worker_pid"), task.get("worker_identity"))
    child_alive = _pid_alive(task.get("child_pid"), task.get("child_identity"))
    heartbeat = task.get("heartbeat_at") or task.get("updated_at")
    age = None
    if heartbeat:
        try:
            from datetime import datetime
            age = (datetime.now().astimezone() - datetime.fromisoformat(heartbeat).astimezone()).total_seconds()
        except (ValueError, TypeError):
            age = None
    if worker_alive and (age is None or age < 30):
        return task
    if not task.get("worker_pid") and (age is None or age < 30):
        return task
    if child_alive or worker_alive:
        kind = "orphaned_agent_process" if child_alive else "unresponsive_worker"
        message = ("The Fiola worker stopped heartbeating while its managed agent process is still alive; resume is blocked to prevent duplicate execution."
                   if child_alive else "The Fiola worker process is alive but its heartbeat is stale; resume is blocked to prevent concurrent execution.")
        error = {"type": kind, "message": message}
        changed = store.transition_if_active(root, task["id"], "recovery_blocked", error)
        if changed:
            store.emit(root, task["id"], "recovery_blocked", message, level="warning",
                       data={"worker_pid": task.get("worker_pid"), "child_pid": task.get("child_pid")})
    elif not worker_alive:
        error = {"type": "worker_interrupted", "message": "Worker process ended before task completion; completed stage artifacts were preserved."}
        changed = store.transition_if_active(root, task["id"], "interrupted", error)
        if changed:
            store.emit(root, task["id"], "worker_interrupted", "Worker process is no longer alive; completed stage artifacts remain available", level="warning")
    return store.get(root, task["id"])


def status(root: Path, task_id: str) -> dict[str, Any]:
    root = root.resolve()
    task = _refresh_activity(root, store.get(root, task_id))
    done = sum(stage["status"] in {"completed", "skipped"} for stage in task["stages"])
    return {"task_id": task_id, "status": task["status"], "current_stage": task.get("stage"),
            "stage_index": task.get("stage_index", 0), "stage_count": len(store.STAGES),
            "completed_stages": done, "progress_percent": round(done * 100 / len(store.STAGES)),
            "worker_pid": task.get("worker_pid"), "active_agent_pid": task.get("child_pid"),
            "heartbeat_at": task.get("heartbeat_at"), "error": task.get("error"),
            "stages": [{"name": row["name"], "status": row["status"], "agent_id": row.get("agent_id"),
                        "started_at": row.get("started_at"), "completed_at": row.get("completed_at"),
                        "error": None if row["status"] in {"completed", "skipped"} else store.decode_json(row.get("error_json"))}
                       for row in task["stages"]]}


def progress(root: Path, task_id: str, after: int = 0, limit: int = 100) -> dict[str, Any]:
    snapshot = status(root, task_id)
    events = store.events(root, task_id, after, limit)
    return {"task_id": task_id, "status": snapshot["status"], "current_stage": snapshot["current_stage"],
            "progress_percent": snapshot["progress_percent"], "events": events,
            "next_after_seq": events[-1]["seq"] if events else after}


def result(root: Path, task_id: str) -> dict[str, Any]:
    root = root.resolve()
    task = store.get(root, task_id)
    directory = store.task_dir(root, task_id)
    outputs = []
    for stage in task["stages"]:
        artifact = stage.get("result_path")
        content = None
        if artifact:
            path = (directory / artifact).resolve()
            try:
                path.relative_to(directory.resolve())
                if path.is_file(): content = path.read_text(encoding="utf-8", errors="replace")[:30000]
            except ValueError:
                content = "Artifact path was rejected because it escaped the task directory."
        if content is None and stage.get("output_excerpt"):
            content = stage["output_excerpt"]
        outputs.append({"stage": stage["name"], "status": stage["status"], "agent_id": stage.get("agent_id"),
                        "output": content, "error": None if stage["status"] in {"completed", "skipped"} else store.decode_json(stage.get("error_json"))})
    partial_root = directory / "artifacts" / "partial"
    partial_artifacts = []
    if partial_root.is_dir():
        for path in sorted(partial_root.iterdir()):
            if not path.is_dir() or path.is_symlink():
                continue
            files = [item.relative_to(path).as_posix() for item in path.rglob("*")
                     if item.is_file() and not item.is_symlink()][:500]
            partial_artifacts.append({"path": str(path.relative_to(directory)).replace("\\", "/"),
                                      "file_count_returned": len(files), "files": files})
    return {"task_id": task_id, "status": task["status"], "current_stage": task.get("stage"),
            "error": task.get("error"), "partial_results": outputs,
            "partial_artifacts": partial_artifacts,
            "artifacts_directory": str(directory / "artifacts")}


def resume(root: Path, task_id: str) -> dict[str, Any]:
    root = root.resolve()
    task = _refresh_activity(root, store.get(root, task_id))
    if task["status"] in store.ACTIVE and (task.get("worker_pid") or task.get("child_pid")):
        return {"task_id": task_id, "status": task["status"], "resumed": False,
                "message": "Task is active or a managed agent process is still running; no duplicate worker was started."}
    if task["status"] not in {"interrupted", "failed", "cancelled", "recovery_blocked"}:
        raise ValueError(f"Task status {task['status']!r} cannot be resumed")
    token = secrets.token_hex(16)
    store.update(root, task_id, status="queued", cancel_requested=0, worker_pid=None, child_pid=None,
                 worker_identity=None, child_identity=None,
                 worker_token=token, error_json=None, attempt=int(task.get("attempt", 1)) + 1)
    store.emit(root, task_id, "task_resumed", "Resuming from the first incomplete stage; completed stage results are retained",
               data={"attempt": int(task.get("attempt", 1)) + 1})
    launched = _launch(root, task_id, token, task["options"].get("_worker_module"))
    return {**launched, "resumed": True}


def _terminate_orphan(root: Path, task_id: str, pid: int) -> dict[str, Any]:
    task = store.get(root, task_id)
    identity = task.get("child_identity")
    if not identity or process_identity(pid) != identity:
        return {"status": "blocked", "reason": "Managed child identity could not be verified; Fiola did not signal a possibly reused PID."}
    if os.name == "nt":
        try:
            result = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True, timeout=10)
            return {"command": "taskkill /PID <managed-child> /T /F", "returncode": result.returncode,
                    "stdout": result.stdout.strip(), "stderr": result.stderr.strip(),
                    "terminated": not _pid_alive(pid, identity)}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    try:
        os.killpg(pid, signal.SIGTERM)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and _pid_alive(pid, identity): time.sleep(.05)
        if _pid_alive(pid, identity): os.killpg(pid, signal.SIGKILL)
        return {"command": "killpg managed child", "terminated": not _pid_alive(pid, identity)}
    except OSError as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}


def cancel(root: Path, task_id: str) -> dict[str, Any]:
    root = root.resolve()
    task = store.get(root, task_id)
    if task["status"] not in store.ACTIVE:
        return {"task_id": task_id, "status": task["status"], "cancel_requested": False,
                "message": "Task is not currently active."}
    worker_alive = _pid_alive(task.get("worker_pid"), task.get("worker_identity"))
    child_alive = _pid_alive(task.get("child_pid"), task.get("child_identity"))
    if not worker_alive and child_alive and task.get("child_pid"):
        termination = _terminate_orphan(root, task_id, int(task["child_pid"]))
        if termination.get("terminated"):
            store.update(root, task_id, status="cancelled", cancel_requested=1, child_pid=None, child_identity=None)
            store.emit(root, task_id, "orphan_agent_terminated", "Verified Fiola-owned orphan agent process tree was terminated", level="warning",
                       data={"termination": termination})
            return {"task_id": task_id, "status": "cancelled", "cancel_requested": True, "termination": termination}
        store.emit(root, task_id, "orphan_agent_termination_blocked", "Could not safely terminate the orphaned process", level="error",
                   data={"termination": termination})
        return {"task_id": task_id, "status": task["status"], "cancel_requested": False, "termination": termination}
    if not worker_alive and not child_alive:
        store.update(root, task_id, status="cancelled", cancel_requested=1, worker_token=None,
                     worker_pid=None, worker_identity=None, child_pid=None, child_identity=None)
        store.emit(root, task_id, "task_cancelled", "Queued or interrupted task cancelled before any managed process remained", level="warning")
        return {"task_id": task_id, "status": "cancelled", "cancel_requested": True}
    store.update(root, task_id, cancel_requested=1, status="cancelling")
    store.emit(root, task_id, "cancellation_requested", "Cancellation requested; Fiola will stop the managed process tree safely")
    return {"task_id": task_id, "status": "cancelling", "cancel_requested": True}

