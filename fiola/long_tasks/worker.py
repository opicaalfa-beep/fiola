from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from . import store
from .manager import process_identity

AGENTS = {
    "analysis": "fiola_independent_reviewer",
    "planning": "fiola_product_researcher",
    "research": "fiola_backend_researcher",
    "design": "fiola_ui_designer",
    "testing": "fiola_qa_engineer",
}


def _agent_for_stage(stage: str, options: dict[str, Any]) -> str | None:
    if stage == "research":
        return {"frontend": "fiola_ux_researcher", "redesign": "fiola_ux_researcher",
                "backend": "fiola_backend_researcher", "research": "fiola_backend_researcher",
                "new": "fiola_product_researcher", "feature": "fiola_product_researcher",
                "audit": "fiola_independent_reviewer"}.get(options.get("mode", "new"), "fiola_product_researcher")
    if stage == "implementation": return options.get("implementation_agent_id")
    return AGENTS.get(stage)


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, default=str)
        stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
    temp.replace(path)


def _read_json(path: Path, default: Any = None) -> Any:
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError): return default


def _digest(path: Path) -> dict[str, Any]:
    h = hashlib.sha256(); size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk); h.update(chunk)
    return {"sha256": h.hexdigest(), "size_bytes": size}


def _snapshot(root: Path) -> dict[str, dict[str, Any]]:
    from ..core import walk_files
    result = {}; total_bytes = 0
    for path in walk_files(root, limit=15001, excluded={".git", ".fiola", ".venv", "venv", "node_modules", "dist", "build", "__pycache__", ".next", "target", ".cache", ".aws", ".azure", ".ssh", ".gnupg"}):
        entry = _digest(path); total_bytes += entry["size_bytes"]
        if total_bytes > 1024 * 1024 * 1024: raise ValueError("Long task workspace exceeds 1 GiB")
        result[path.relative_to(root).as_posix()] = entry
        if len(result) > 15000: raise ValueError("Long task workspace exceeds 15000 files")
    return result


def _workspace(root: Path, directory: Path) -> tuple[Path, dict[str, dict[str, Any]]]:
    from ..policy import _copy_workspace
    workspace = directory / "workspace"
    snapshot_path = directory / "source-snapshot.json"
    ready_path = directory / "workspace-ready.json"
    snapshot = _read_json(snapshot_path)
    if snapshot is None:
        snapshot = _snapshot(root)
        _write_json(snapshot_path, snapshot)
    ready = _read_json(ready_path)
    snapshot_hash = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode("utf-8")).hexdigest()
    if ready and ready.get("snapshot_sha256") != snapshot_hash:
        raise RuntimeError("Persistent task workspace snapshot does not match its source manifest")
    if not ready:
        if workspace.exists():
            if workspace.resolve().parent != directory.resolve() or workspace.name != "workspace":
                raise RuntimeError("Refusing to rebuild a task workspace outside its owned task directory")
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True)
        _copy_workspace(root, workspace, snapshot)
        _write_json(ready_path, {"snapshot_sha256": snapshot_hash, "file_count": len(snapshot), "created_at": store.utcnow()})
        store.emit(root, directory.name, "workspace_ready", "Persistent isolated workspace created",
                   data={"file_count": len(snapshot), "workspace": str(workspace)})
    return workspace, snapshot


def _prepare_implementation_attempt(directory: Path, workspace: Path, previous_status: str,
                                    previous_attempt: int, next_attempt: int) -> Path | None:
    """Checkpoint before writing and restart incomplete writes from that checkpoint.

    An interrupted writer's entire workspace is retained under artifacts/partial,
    while the next attempt starts from the exact pre-implementation state. This
    avoids layering a replayed implementation over uncheckpointed partial edits.
    """
    checkpoint_root = directory / "artifacts" / "checkpoints"
    checkpoint = checkpoint_root / "implementation-baseline"
    checkpoint_root.mkdir(parents=True, exist_ok=True)
    if not checkpoint.exists():
        if previous_attempt > 0 and previous_status in {"running", "failed", "cancelled"}:
            raise RuntimeError("Cannot safely resume an incomplete implementation: its durable baseline checkpoint is missing.")
        temp_checkpoint = directory / f".implementation-baseline-{os.getpid()}.tmp"
        if temp_checkpoint.exists(): shutil.rmtree(temp_checkpoint)
        shutil.copytree(workspace, temp_checkpoint, symlinks=True)
        os.replace(temp_checkpoint, checkpoint)

    incomplete = previous_attempt > 0 and previous_status in {"running", "failed", "cancelled"}
    if not incomplete:
        return None

    partial_root = directory / "artifacts" / "partial"
    partial_root.mkdir(parents=True, exist_ok=True)
    archive = partial_root / f"implementation-attempt-{previous_attempt}"
    if archive.exists():
        archive = partial_root / f"implementation-attempt-{previous_attempt}-resume-{next_attempt}"
    if workspace.exists():
        os.replace(workspace, archive)

    restore = directory / f".workspace-restore-{os.getpid()}.tmp"
    if restore.exists(): shutil.rmtree(restore)
    shutil.copytree(checkpoint, restore, symlinks=True)
    os.replace(restore, workspace)
    return archive if archive.exists() else None


def _safe_target(root: Path, relative: str) -> Path:
    parts = PurePosixPath(relative).parts
    if not relative or PurePosixPath(relative).is_absolute() or ".." in parts or ".fiola" in parts:
        raise ValueError(f"Unsafe commit path: {relative}")
    current = root
    for part in parts[:-1]:
        current = current / part
        if current.is_symlink(): raise ValueError(f"Commit path crosses a symlink: {relative}")
    target = root.joinpath(*parts).resolve()
    target.relative_to(root.resolve())
    return root.joinpath(*parts)


def _commit_workspace(root: Path, task_id: str, workspace: Path, before: dict[str, dict[str, Any]],
                      allowlist: list[str] | None) -> dict[str, Any]:
    task_directory = store.task_dir(root, task_id)
    commit_dir = task_directory / "commit"
    journal_path = commit_dir / "journal.json"
    journal = _read_json(journal_path)
    if journal and journal.get("status") == "promoted": return journal
    if journal and journal.get("status") == "promoting":
        conflicts = []
        for relative in reversed(journal.get("changed_paths", [])):
            target = _safe_target(root, relative)
            after = journal["after"].get(relative)
            current = _digest(target) if target.is_file() and not target.is_symlink() else None
            if current == after:
                backup = commit_dir / "backups" / Path(relative)
                if relative in journal["before"]:
                    target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(backup, target)
                else:
                    target.unlink(missing_ok=True)
            elif current != journal["before"].get(relative):
                conflicts.append(relative)
        if conflicts:
            journal["status"] = "rollback_conflict"; journal["conflicts"] = conflicts; _write_json(journal_path, journal)
            return journal
        journal["status"] = "rolled_back"; _write_json(journal_path, journal)

    after = _snapshot(workspace)
    changed = sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
    if allowlist is not None:
        rejected = [path for path in changed if not any(path == item or path.startswith(item + "/") for item in allowlist)]
        if rejected: return {"status": "scope_violation", "changed_paths": changed, "rejected_paths": rejected}
    conflicts = []
    current_before = {}
    for relative in changed:
        target = _safe_target(root, relative)
        current = _digest(target) if target.is_file() and not target.is_symlink() else None
        current_before[relative] = current
        if current != before.get(relative): conflicts.append(relative)
    if conflicts: return {"status": "source_changed_during_task", "changed_paths": changed, "conflicts": conflicts}

    commit_dir.mkdir(parents=True, exist_ok=True); backup_root = commit_dir / "backups"
    for relative in changed:
        if relative in before:
            backup = backup_root / Path(relative); backup.parent.mkdir(parents=True, exist_ok=True)
            source = _safe_target(root, relative); shutil.copy2(source, backup)
    journal = {"task_id": task_id, "status": "promoting", "changed_paths": changed,
               "before": {path: before.get(path) for path in changed},
               "current_before": current_before,
               "after": {path: after.get(path) for path in changed}, "applied": []}
    _write_json(journal_path, journal)
    try:
        for relative in changed:
            target = _safe_target(root, relative)
            if relative not in after:
                target.unlink(missing_ok=True)
            else:
                staged = workspace / Path(relative); target.parent.mkdir(parents=True, exist_ok=True)
                temp = target.with_name(target.name + f".fiola-{task_id}.tmp")
                try:
                    shutil.copy2(staged, temp); temp.replace(target)
                finally:
                    temp.unlink(missing_ok=True)
            journal["applied"].append(relative); _write_json(journal_path, journal)
    except Exception as exc:
        journal["error"] = f"{type(exc).__name__}: {exc}"; _write_json(journal_path, journal)
        return {**journal, "status": "promoting", "error": journal["error"]}
    journal["status"] = "promoted"; journal["promoted_at"] = store.utcnow(); _write_json(journal_path, journal)
    return journal


def _stage_prompt(stage: str, request: str, prior: list[tuple[str, str]], workspace: Path) -> str:
    summaries = "\n\n".join(f"## {name}\n{text[-12000:]}" for name, text in prior if text)
    tasks = {
        "analysis": "Analyze the project and the user's request. Read the relevant source files. Describe current behavior, structure, constraints, and evidence-backed opportunities. Do not change files.",
        "planning": "Create a concrete implementation plan from the request and project analysis. List files, dependencies, risks, and acceptance checks. Do not change files.",
        "research": "Research the technical decisions needed for this project using the repository and its existing documentation. Avoid unnecessary external dependencies and do not change files.",
        "design": "Produce the interaction and visual design direction appropriate to this request and project. Include responsive behavior, states, accessibility, and component guidance. Do not change files.",
        "implementation": "Implement the approved plan in this persistent isolated task workspace. First inspect the existing workspace and any partial edits from a previous attempt. Continue from what is already present; preserve completed work and avoid repeating or reverting changes. Change only the requested project files. Do not modify .fiola state, credentials, or repository metadata.",
        "testing": "Run relevant project tests and checks against this task workspace. Report exact commands and observed outcomes. Do not change source or test files. Do not claim checks you did not run.",
    }
    return (f"LONG TASK STAGE: {stage}\nPROJECT WORKSPACE: {workspace}\n\nUSER REQUEST\n{request}\n\n"
            f"PREVIOUS COMPLETED STAGES\n{summaries or '(none)'}\n\nASSIGNMENT\n{tasks[stage]}\n"
            "Save concise, evidence-based stage findings in your response. Preserve user scope and existing approval/sandbox policy.")


def _save_stage(root: Path, task_id: str, stage: str, agent_id: str | None, status: str,
                result: dict[str, Any], attempt: int) -> Path:
    directory = store.task_dir(root, task_id) / "artifacts" / "stages"
    path = directory / f"{stage}-attempt-{attempt}.json"
    _write_json(path, result)
    excerpt = str(result.get("output", ""))[-12000:]
    stage_error = result.get("error")
    if status not in {"completed", "skipped"} and not stage_error:
        stage_error = {"status": result.get("status", status), "stderr": result.get("stderr"),
                       "execution_log": result.get("execution_log")}
    store.stage_update(root, task_id, stage, status=status, agent_id=agent_id,
                       completed_at=store.utcnow(), result_path=str(path.relative_to(store.task_dir(root, task_id))),
                       output_excerpt=excerpt, error_json=stage_error)
    return path


def _perform_visual(root: Path, workspace: Path, options: dict[str, Any], request: str,
                    prior: list[tuple[str, str]], cancel_event: threading.Event,
                    task_id: str) -> dict[str, Any]:
    url = options.get("visual_url")
    if not url:
        return {"status": "skipped", "reason": "No visual_url was supplied; Fiola did not claim screenshot or vision review."}
    from ..visual import capture
    from ..orchestration.registry import get_agent
    from ..orchestration.runtime import run_agent
    captured = capture(workspace, url, viewports=[390, 1280], allow_remote=False, max_pages=10)
    report_path = Path(captured["artifact_directory"]) / "report.json"
    selected = [row for row in captured.get("viewports", []) if row.get("screenshot")][:8]
    screenshots = [workspace / row["screenshot"] for row in selected]
    if not screenshots:
        return {"status": "blocked", "reason": "Playwright did not produce screenshots.", "capture": captured}
    from ..design import build_visual_critic_task, validate_visual_critic_output
    visual_metrics = [{"path": row["screenshot"], "viewport": row.get("viewportWidth"),
                       "metrics": {key: value for key, value in row.items() if key not in {"screenshot", "url"}}}
                      for row in selected]
    task = build_visual_critic_task(report_path, screenshots, visual_metrics, False) + f"\n\nUSER REQUEST: {request}"
    response = run_agent(get_agent("fiola_independent_reviewer"), task, workspace, options.get("provider", "codex"),
                         False, options.get("timeout", 900), cancel_event=cancel_event,
                         task_id=f"{task_id}:visual_qa", codex_windows_sandbox=options.get("codex_windows_sandbox"),
                         image_paths=screenshots,
                         progress_callback=lambda e: store.emit(root, task_id, "agent_output", "Visual reviewer produced output", stage="visual_qa", data=e),
                         process_callback=lambda e: store.update(root, task_id, child_pid=e.get("pid"), child_identity=process_identity(e.get("pid"))))
    response["capture_artifact"] = str(report_path.relative_to(workspace)).replace("\\", "/")
    response["screenshots"] = [str(path.relative_to(workspace)).replace("\\", "/") for path in screenshots]
    image_analysis = validate_visual_critic_output(response.get("output", ""), len(screenshots))
    image_evidence = response.get("execution_log", {}).get("image_evidence", [])
    response["image_analysis_validation"] = image_analysis
    response["visual_analysis_verified"] = (response.get("status") == "completed" and image_analysis.get("valid")
                                               and len(image_evidence) == len(screenshots))
    return response


def run(root: Path, task_id: str, token: str) -> None:
    root = root.resolve(); directory = store.task_dir(root, task_id)
    if not store.claimed(root, task_id, token, os.getpid(), process_identity(os.getpid())): return
    store.emit(root, task_id, "worker_started", "Detached task worker claimed the task", data={"pid": os.getpid()})
    heartbeat_stop = threading.Event(); cancel_event = threading.Event()
    def heartbeat() -> None:
        while not heartbeat_stop.wait(3):
            try: store.update(root, task_id, heartbeat_at=store.utcnow())
            except Exception: pass
    def watch_cancel() -> None:
        while not heartbeat_stop.wait(.25):
            try:
                with closing(store.connect(root)) as db:
                    row = db.execute("SELECT cancel_requested FROM tasks WHERE id=?", (task_id,)).fetchone()
                if row and row[0]: cancel_event.set(); return
            except Exception: pass
    threading.Thread(target=heartbeat, name=f"fiola-heartbeat-{task_id}", daemon=True).start()
    threading.Thread(target=watch_cancel, name=f"fiola-cancel-{task_id}", daemon=True).start()
    try:
        task = store.get(root, task_id); options = task["options"]; request = task["request"]
        from ..configuration import get_config
        from ..orchestration.registry import get_agent
        from ..orchestration.runtime import run_agent
        config = get_config("project", root)
        store.update(root, task_id, stage="preparing_workspace", stage_index=0)
        store.emit(root, task_id, "workspace_preparation_started", "Preparing the isolated task workspace")
        workspace, before = _workspace(root, directory)
        before_path = directory / "source-snapshot.json"
        _write_json(before_path, before)
        outputs: list[tuple[str, str]] = []
        for index, stage in enumerate(store.STAGES):
            if stage == "final_verification":
                continue
            if cancel_event.is_set():
                store.stage_update(root, task_id, stage, status="pending")
                break
            current = store.get(root, task_id)
            existing = next(row for row in current["stages"] if row["name"] == stage)
            if existing["status"] in {"completed", "skipped"}:
                if existing.get("output_excerpt"): outputs.append((stage, existing["output_excerpt"]))
                continue
            store.update(root, task_id, stage=stage, stage_index=index, status="running", child_pid=None, child_identity=None)
            attempt = int(existing.get("attempt", 0)) + 1
            store.stage_update(root, task_id, stage, status="running", started_at=store.utcnow(), attempt=attempt, error_json=None)
            store.emit(root, task_id, "stage_started", f"Stage {stage} started", stage=stage, data={"stage_index": index + 1, "attempt": attempt})
            if stage == "implementation" and not options.get("writable"):
                skipped = {"status": "skipped", "reason": "Implementation was not authorized; start with writable=true and an explicit scope/path allowlist."}
                _save_stage(root, task_id, stage, options.get("implementation_agent_id"), "skipped", skipped, attempt)
                outputs.append((stage, skipped["reason"]))
                store.emit(root, task_id, "stage_skipped", "Implementation was skipped because write authorization was not supplied", stage=stage, level="warning")
                continue
            if stage == "implementation" and config.get("permissions", {}).get("mode") == "read_only":
                raise PermissionError("Fiola project permissions are read_only; implementation stage was not started.")
            recovery_archive = None
            if stage == "implementation":
                recovery_archive = _prepare_implementation_attempt(
                    directory, workspace, existing["status"], int(existing.get("attempt", 0)), attempt)
                if recovery_archive:
                    store.emit(root, task_id, "partial_implementation_archived",
                               "Incomplete implementation workspace preserved; retry restored the pre-write checkpoint",
                               stage=stage, level="warning",
                               data={"archive": str(recovery_archive.relative_to(directory)).replace("\\", "/"),
                                     "retry_attempt": attempt})
            if stage == "visual_qa":
                visual = _perform_visual(root, workspace, options, request, outputs, cancel_event, task_id)
                stage_status = visual.get("status", "failed")
                _save_stage(root, task_id, stage, "fiola_independent_reviewer" if options.get("visual_url") else None,
                            "completed" if stage_status == "completed" and visual.get("visual_analysis_verified") else "skipped" if stage_status == "skipped" else "blocked", visual, attempt)
                outputs.append((stage, str(visual.get("output") or visual.get("reason") or visual.get("status"))))
                store.emit(root, task_id, "stage_finished", f"Visual QA stage {stage_status}", stage=stage, level="info" if stage_status in {"completed", "skipped"} else "warning", data={"visual_analysis_verified": visual.get("visual_analysis_verified", False)})
                continue
            agent_id = _agent_for_stage(stage, options)
            if not agent_id: raise ValueError(f"No registered agent was selected for stage {stage}")
            agent = get_agent(agent_id)
            stage_root = workspace if stage in {"implementation", "testing"} else root
            stage_task = _stage_prompt(stage, request, outputs, workspace)
            if recovery_archive:
                stage_task += ("\n\nRECOVERY NOTE: An incomplete prior implementation was preserved in Fiola's partial-result artifacts. "
                               "The active workspace was restored from its pre-implementation checkpoint. Re-evaluate the approved plan "
                               "and implement the required changes from this clean baseline; do not assume prior partial edits are present.")
            writable = stage == "implementation"
            store.stage_update(root, task_id, stage, agent_id=agent.id)
            last_event = [0.0]
            def on_progress(event: dict[str, Any]) -> None:
                now = time.monotonic()
                event_type = event.get("provider_event_type", "")
                if event.get("first_output") or event_type.startswith("item.") or now - last_event[0] >= 2:
                    last_event[0] = now
                    store.emit(root, task_id, "agent_output", "Agent process emitted output", stage=stage, data=event)
                    old = next((row for row in store.get(root, task_id)["stages"] if row["name"] == stage), {})
                    excerpt = ((old.get("output_excerpt") or "") + "\n" + str(event.get("snippet", ""))) [-12000:]
                    store.stage_update(root, task_id, stage, output_excerpt=excerpt)
            def on_process(event: dict[str, Any]) -> None:
                store.update(root, task_id, child_pid=event.get("pid"), child_identity=process_identity(event.get("pid")))
                store.emit(root, task_id, "agent_process", "Managed agent subprocess state changed", stage=stage, data=event)
            result = run_agent(agent, stage_task, stage_root, options.get("provider", "codex"), writable,
                               options.get("timeout", 900), cancel_event=cancel_event,
                               task_id=f"{task_id}:{stage}:{agent.id}",
                               codex_windows_sandbox=options.get("codex_windows_sandbox"), stage=stage,
                               progress_callback=on_progress, process_callback=on_process)
            _save_stage(root, task_id, stage, agent.id, result.get("status", "failed"), result, attempt)
            store.update(root, task_id, child_pid=None, child_identity=None)
            if result.get("status") == "completed":
                outputs.append((stage, result.get("output", "")))
                store.emit(root, task_id, "stage_finished", f"Stage {stage} completed", stage=stage,
                           data={"agent_id": agent.id, "exit_code": result.get("returncode"), "execution_log": result.get("execution_log")})
            else:
                status = "cancelled" if result.get("status") == "cancelled" else "failed"
                store.update(root, task_id, status=status, error_json={"stage": stage, "agent_id": agent.id,
                    "status": result.get("status"), "stderr": result.get("stderr"), "execution_log": result.get("execution_log")})
                store.emit(root, task_id, "stage_failed", f"Stage {stage} ended with {result.get('status')}", stage=stage, level="error",
                           data={"agent_id": agent.id, "exit_code": result.get("returncode"), "stderr": result.get("stderr"), "execution_log": result.get("execution_log")})
                return

        task = store.get(root, task_id)
        if cancel_event.is_set():
            store.update(root, task_id, status="cancelled", child_pid=None, child_identity=None)
            store.emit(root, task_id, "task_cancelled", "Task cancelled; completed stage outputs were retained", level="warning")
            return

        # Final verification is deterministic. The journal makes promotion recoverable after worker termination.
        if options.get("writable"):
            allowlist = options.get("write_paths")
            commit = _commit_workspace(root, task_id, workspace, before, allowlist)
            _write_json(directory / "artifacts" / "commit-result.json", commit)
            if commit.get("status") != "promoted":
                store.stage_update(root, task_id, "final_verification", status="failed", started_at=store.utcnow(), completed_at=store.utcnow(),
                                   error_json=commit)
                store.update(root, task_id, status="failed", error_json={"stage": "final_verification", "commit": commit})
                store.emit(root, task_id, "promotion_failed", "Final verification did not promote changes", stage="final_verification", level="error", data=commit)
                return
        else:
            commit = {"status": "not_authorized", "message": "No source project writes were requested or authorized."}
            _write_json(directory / "artifacts" / "commit-result.json", commit)
        stage = "final_verification"
        current = store.get(root, task_id)
        final_row = next(row for row in current["stages"] if row["name"] == stage)
        final_attempt = int(final_row.get("attempt", 0)) + 1
        final_result = {"status": "completed" if options.get("writable") and commit.get("status") == "promoted" else "partial",
                        "commit": commit,
                        "completed_stages": [row["name"] for row in current["stages"] if row["status"] == "completed"],
                        "skipped_or_blocked_stages": [row["name"] for row in current["stages"] if row["status"] in {"skipped", "blocked"}],
                        "workspace": str(workspace), "artifact_directory": str(directory / "artifacts")}
        _save_stage(root, task_id, stage, None, "completed" if options.get("writable") else "completed", final_result, final_attempt)
        # A real task may have intentionally skipped visual review or writing; report partial explicitly.
        all_stages = store.get(root, task_id)["stages"]
        has_gaps = any(row["status"] in {"skipped", "blocked"} for row in all_stages)
        final_status = "completed_with_gaps" if has_gaps or not options.get("writable") else "completed"
        _write_json(directory / "artifacts" / "result.json", {"task_id": task_id, "status": final_status,
                    "stage_statuses": {row["name"]: row["status"] for row in all_stages}, "commit": commit,
                    "worker_pid": os.getpid(), "completed_at": store.utcnow()})
        store.update(root, task_id, status=final_status, stage=None, child_pid=None, child_identity=None,
                     result_json={"artifact": "artifacts/result.json", "commit": commit})
        store.emit(root, task_id, "task_finished", f"Task finished with status {final_status}", data={"commit": commit})
    except Exception as exc:
        details = {"type": type(exc).__name__, "message": str(exc), "stage": store.get(root, task_id).get("stage")}
        current = store.get(root, task_id)
        if current.get("stage") in store.STAGES:
            store.stage_update(root, task_id, current["stage"], status="failed", completed_at=store.utcnow(), error_json=details)
        store.update(root, task_id, status="failed", error_json=details, child_pid=None, child_identity=None)
        store.emit(root, task_id, "worker_error", "Task worker failed; completed stage artifacts were preserved", level="error", data=details)
    finally:
        heartbeat_stop.set()
        try: store.update(root, task_id, heartbeat_at=store.utcnow())
        except Exception: pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True); parser.add_argument("--task-id", required=True); parser.add_argument("--token", required=True)
    args = parser.parse_args(argv)
    run(Path(args.root), args.task_id, args.token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

