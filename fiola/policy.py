"""Transactional, path-scoped workspaces for Fiola-managed agent writes."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from .core import ensure_project, is_sensitive_file, walk_files
from .memory import scrub
from .orchestration.registry import get_agent
from .orchestration.runtime import run_agent

MAX_SCOPE_FILES = 15000
MAX_SCOPE_BYTES = 1024 * 1024 * 1024
SKIP_STAGE_DIRS = {".git", ".fiola", ".venv", "venv", "node_modules", "dist", "build", "__pycache__", ".next", "target", ".cache", ".aws", ".azure", ".ssh", ".gnupg"}


def _digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), size


def _snapshot(root: Path) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}
    total = 0
    for path in walk_files(root, limit=MAX_SCOPE_FILES + 1, excluded=SKIP_STAGE_DIRS):
        if is_sensitive_file(path):
            continue
        relative = path.relative_to(root).as_posix()
        digest, size = _digest(path)
        files[relative] = {"sha256": digest, "size_bytes": size}
        total += size
        if total > MAX_SCOPE_BYTES:
            raise ValueError(f"Scoped execution workspace exceeds {MAX_SCOPE_BYTES} bytes")
    if len(files) > MAX_SCOPE_FILES:
        raise ValueError(f"Scoped execution workspace exceeds {MAX_SCOPE_FILES} files")
    return files


def _safe_relative(raw: str) -> str:
    value = raw.replace("\\", "/").strip()
    path = PurePosixPath(value)
    if not value or path.is_absolute() or re.match(r"^[A-Za-z]:", value) or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError(f"Invalid project-relative write path: {raw!r}")
    normalized = path.as_posix().rstrip("/")
    first = normalized.split("/", 1)[0].casefold()
    if first in {".fiola", ".git", "node_modules", ".venv", "venv"} or is_sensitive_file(Path(normalized)):
        raise ValueError(f"Write path is protected from scoped agent promotion: {raw!r}")
    return normalized


def _is_allowed(path: str, allowlist: list[str] | None) -> bool:
    if allowlist is None:
        return True
    return any(path == allowed or path.startswith(allowed + "/") for allowed in allowlist)


def _copy_workspace(source: Path, destination: Path, snapshot: dict[str, dict[str, Any]]) -> None:
    for relative in snapshot:
        src = source / Path(relative)
        dst = destination / Path(relative)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _ensure_no_symlink_parent(root: Path, relative: str) -> Path:
    current = root
    parts = PurePosixPath(relative).parts
    for part in parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"Refusing scoped write through a symbolic link: {relative}")
    target = root.joinpath(*parts)
    resolved = target.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"Scoped write escapes the project: {relative}") from exc
    return target


def _promote(root: Path, stage: Path, before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]],
             allowlist: list[str] | None) -> dict[str, Any]:
    changed = sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
    rejected = [path for path in changed if not _is_allowed(path, allowlist)]
    if rejected:
        return {"status": "scope_violation", "changed_paths": changed, "rejected_paths": rejected, "promoted_paths": []}

    conflicts = []
    for relative in changed:
        target = _ensure_no_symlink_parent(root, relative)
        current = None
        if target.exists():
            if target.is_symlink() or not target.is_file():
                conflicts.append(relative)
                continue
            digest, size = _digest(target)
            current = {"sha256": digest, "size_bytes": size}
        if current != before.get(relative):
            conflicts.append(relative)
    if conflicts:
        return {"status": "source_changed_during_run", "changed_paths": changed, "conflicts": conflicts, "promoted_paths": []}

    backup_dir = Path(tempfile.mkdtemp(prefix="fiola-scoped-rollback-"))
    backups: dict[str, Path] = {}
    applied: list[str] = []
    try:
        for relative in changed:
            target = _ensure_no_symlink_parent(root, relative)
            if target.exists():
                backup = backup_dir / Path(relative)
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup)
                backups[relative] = backup
        for relative in changed:
            target = _ensure_no_symlink_parent(root, relative)
            if relative not in after:
                target.unlink(missing_ok=True)
            else:
                staged = stage / Path(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                temp_target = target.with_name(target.name + f".fiola-{os.getpid()}.tmp")
                try:
                    shutil.copy2(staged, temp_target)
                    temp_target.replace(target)
                finally:
                    temp_target.unlink(missing_ok=True)
            applied.append(relative)
    except Exception:
        for relative in reversed(applied):
            target = _ensure_no_symlink_parent(root, relative)
            backup = backups.get(relative)
            if backup is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup, target)
        raise
    finally:
        shutil.rmtree(backup_dir, ignore_errors=True)
    return {"status": "promoted", "changed_paths": changed, "promoted_paths": changed, "rejected_paths": []}


def execute_scoped(root: Path, task: str, agent_id: str, write_scope: str,
                   write_paths: list[str] | None = None, provider: str = "codex",
                   timeout: int = 900, codex_windows_sandbox: str | None = None) -> dict[str, Any]:
    """Run one official agent in a disposable workspace and promote only allowed paths."""
    root = root.resolve()
    if not root.is_dir():
        raise ValueError("Workspace root must be an existing directory")
    if write_scope not in {"frontend-only", "backend-only", "admin-only", "full"}:
        raise ValueError("write_scope must be frontend-only, backend-only, admin-only or full")
    if timeout < 30 or timeout > 1800:
        raise ValueError("timeout must be between 30 and 1800 seconds")
    if write_scope != "full" and not write_paths:
        raise ValueError("Scoped writes require explicit project-relative write_paths")
    if write_paths is not None and (not isinstance(write_paths, list) or not 1 <= len(write_paths) <= 50):
        raise ValueError("write_paths must contain 1 to 50 project-relative paths")
    allowlist = sorted({_safe_relative(item) for item in write_paths}) if write_paths else None
    agent = get_agent(agent_id)
    ensure_project(root)
    started = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run_id = f"scoped-{stamp}"
    run_dir = root / ".fiola" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    stage = Path(tempfile.mkdtemp(prefix="fiola-scoped-workspace-"))
    result: dict[str, Any]
    policy_result: dict[str, Any] = {"status": "not_run", "write_scope": write_scope, "allowed_paths": allowlist}
    before: dict[str, dict[str, Any]] = {}
    try:
        before = _snapshot(root)
        _copy_workspace(root, stage, before)
        from .context import prepare_task_context
        from .core import load_config
        config = load_config(root)
        policy = config.get("permissions", {}).get("mode", "plan_approve")
        if policy == "read_only":
            raise PermissionError("Fiola permissions.mode is read_only; scoped execution requires the existing writable permission")
        scoped_task = (f"Execution policy: {write_scope}. Work only in this disposable workspace. "
                       f"Only these project-relative paths may be promoted to the user's project: {json.dumps(allowlist, ensure_ascii=False) if allowlist is not None else 'all non-protected paths'}. "
                       "Do not modify project memory, Fiola settings, VCS metadata, dependency caches, or credential files. "
                       "Fiola will reject promotion of any changed path outside the allowlist.\n\n" + task)
        context = prepare_task_context(stage, scoped_task)
        result = run_agent(agent, scoped_task, stage, provider, True, timeout,
                           task_id=f"{run_id}:{agent.id}", codex_windows_sandbox=codex_windows_sandbox,
                           context_packet=context, stage="implementation")
        after = _snapshot(stage)
        if result.get("status") == "completed":
            policy_result = _promote(root, stage, before, after, allowlist)
            if policy_result["status"] != "promoted":
                result["status"] = "blocked"
                result["error"] = "Scoped promotion was rejected; the original project was left unchanged."
        else:
            policy_result = {"status": "not_promoted", "changed_paths": sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path)),
                             "promoted_paths": [], "reason": result.get("status")}
    except Exception as exc:
        result = {"agent": agent.id, "provider": provider, "status": "blocked" if isinstance(exc, (PermissionError, ValueError)) else "failed",
                  "error": f"{type(exc).__name__}: {exc}"}
        policy_result = {"status": "not_promoted", "promoted_paths": [], "reason": result["error"]}
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    ended = datetime.now(timezone.utc).isoformat()
    result_path = run_dir / "agent-result.json"
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    (run_dir / "write-policy.json").write_text(json.dumps(policy_result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    state = {"id": run_id, "kind": "scoped-agent-run", "agent_id": agent.id, "provider": provider,
             "write_scope": write_scope, "allowed_paths": allowlist, "status": result.get("status", "failed"),
             "promotion": policy_result, "started_at": started, "completed_at": ended,
             "execution_log": result.get("execution_log"), "result_artifact": str(result_path.relative_to(root)).replace("\\", "/"),
             "policy_artifact": str((run_dir / "write-policy.json").relative_to(root)).replace("\\", "/")}
    (run_dir / "state.json").write_text(json.dumps(state, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return {**state, "output": scrub(str(result.get("output", "")))[-30000:], "error": scrub(str(result.get("error", "")))[-4000:]}
