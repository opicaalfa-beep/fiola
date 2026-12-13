"""Nonce-backed, temporary-state host integration verification."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import sys
try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .core import inspect_project
from .integrations import discover
from .memory import add as memory_add, search as memory_search
from .orchestration.registry import load_agents

PLATFORMS = {"codex", "antigravity", "claude"}
CLIENT_ALIASES = {"codex": ("codex",), "antigravity": ("antigravity", "gemini"), "claude": ("claude",)}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _paths(root: Path) -> tuple[Path, Path, Path]:
    base = root / ".fiola" / "verification"
    return base / "sessions", base / "results", base / "workspaces"


def create_probe_session(root: Path, platform: str = "codex", timeout_seconds: int = 600) -> dict[str, Any]:
    root = root.resolve()
    if platform not in PLATFORMS:
        raise ValueError("Unsupported platform. Choose codex, antigravity or claude.")
    if not 30 <= timeout_seconds <= 900:
        raise ValueError("Verification timeout must be between 30 and 900 seconds.")
    sessions, results, workspaces = _paths(root)
    sessions.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    workspaces.mkdir(parents=True, exist_ok=True)
    session_id = uuid.uuid4().hex
    nonce = __import__("secrets").token_urlsafe(24)
    created = _now()
    manifest = {
        "session_id": session_id,
        "nonce_sha256": hashlib.sha256(nonce.encode("utf-8")).hexdigest(),
        "platform": platform,
        "project_root": str(root),
        "created_at": _stamp(created),
        "expires_at": _stamp(created + timedelta(seconds=timeout_seconds)),
        "status": "pending",
    }
    (sessions / f"{session_id}.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"session_id": session_id, "nonce": nonce, "platform": platform, "expires_at": manifest["expires_at"],
            "result_path": str(results / f"{session_id}.json"), "timeout_seconds": timeout_seconds}


def _host_config(root: Path, platform: str) -> tuple[Path, dict[str, Any]]:
    if platform == "codex":
        config_path = root / ".codex" / "config.toml"
        if not config_path.is_file():
            return config_path, {}
        try:
            with config_path.open("rb") as stream:
                config = tomllib.load(stream)
        except (OSError, tomllib.TOMLDecodeError):
            return config_path, {}
        return config_path, config.get("mcp_servers", {}).get("fiola", {})
    config_path = root / (".agents/mcp_config.json" if platform == "antigravity" else ".mcp.json")
    if not config_path.is_file():
        return config_path, {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return config_path, {}
    return config_path, data.get("mcpServers", {}).get("fiola", {})


def _integration_check(root: Path, platform: str) -> dict[str, Any]:
    manifest_path = root / ".fiola" / "integrations" / f"{platform}.json"
    config_path, entry = _host_config(root, platform)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        manifest = {}
    expected_args = ["-m", "fiola.cli", "mcp-serve"]
    command_matches = bool(entry.get("command")) and Path(str(entry["command"])).resolve() == Path(sys.executable).resolve()
    args_match = entry.get("args") == expected_args
    connected = manifest.get("platform") == platform and manifest.get("scope") == "project" and manifest.get("owns_mcp") is True
    configured = command_matches and args_match
    return {"status": "PASS" if connected and configured else "FAIL", "platform": platform,
            "manifest_connected": connected, "mcp_command_matches_runtime": command_matches,
            "mcp_args_match": args_match, "configuration_path": str(config_path),
            "manifest_path": str(manifest_path)}


def _catalog_checks(root: Path, platform: str) -> tuple[dict[str, Any], dict[str, Any]]:
    package_root = Path(__file__).resolve().parent / "data"
    skills_root = package_root / "skills"
    skill_dirs = sorted(path for path in skills_root.iterdir() if path.is_dir()) if skills_root.is_dir() else []
    invalid_skills = []
    for folder in skill_dirs:
        skill_file = folder / "SKILL.md"
        content = skill_file.read_text(encoding="utf-8") if skill_file.is_file() else ""
        if not content.startswith("---\n") or "name:" not in content[:500] or "description:" not in content[:500]:
            invalid_skills.append(folder.name)
    skill_mirror = root / (".claude/skills" if platform == "claude" else ".agents/skills")
    installed_skills = sorted(path.parent.name for path in skill_mirror.glob("*/SKILL.md")) if skill_mirror.is_dir() else []
    skill_result = {"status": "PASS" if skill_dirs and not invalid_skills and installed_skills else "FAIL",
                    "canonical_count": len(skill_dirs), "invalid": invalid_skills,
                    "workspace_mirror": str(skill_mirror), "workspace_skill_count": len(installed_skills)}

    agents = load_agents()
    ids = [agent.id for agent in agents]
    agents_root = root / ({"codex": ".codex/agents", "antigravity": ".agents/agents", "claude": ".claude/agents"}[platform])
    installed_agents = sorted(agents_root.glob("*.toml" if platform == "codex" else "*.md")) if agents_root.is_dir() else []
    agent_result = {"status": "PASS" if len(ids) == 13 and len(set(ids)) == len(ids) and installed_agents else "FAIL",
                    "canonical_count": len(ids), "unique_ids": len(set(ids)),
                    "workspace_agent_path": str(agents_root), "workspace_agent_count": len(installed_agents)}
    return skill_result, agent_result


def _client_identity(platform: str, client_info: dict[str, Any] | None) -> dict[str, Any]:
    name = str((client_info or {}).get("name", ""))
    version = str((client_info or {}).get("version", ""))
    aliases = CLIENT_ALIASES[platform]
    recognized = any(alias in name.casefold() for alias in aliases)
    return {"status": "PASS" if recognized else "BLOCKED", "requested_platform": platform,
            "client_name": name or None, "client_version": version or None,
            "identity_source": "MCP initialize.clientInfo", "identity_verified": recognized}


def run_integration_probe(root: Path, args: dict[str, Any], client_info: dict[str, Any] | None = None) -> dict[str, Any]:
    root = root.resolve()
    session_id = str(args.get("session_id", ""))
    nonce = str(args.get("nonce", ""))
    platform = str(args.get("platform", ""))
    if not re.fullmatch(r"[a-f0-9]{32}", session_id):
        raise ValueError("Invalid verification session ID")
    if platform not in PLATFORMS:
        raise ValueError("Unsupported platform. Choose codex, antigravity or claude.")
    if len(nonce) < 24 or len(nonce) > 100:
        raise ValueError("Invalid verification nonce")

    sessions, results, workspaces = _paths(root)
    session_path = sessions / f"{session_id}.json"
    result_path = results / f"{session_id}.json"
    if not session_path.is_file():
        raise ValueError("Verification session not found in this project")
    session = json.loads(session_path.read_text(encoding="utf-8"))
    expected_hash = str(session.get("nonce_sha256", ""))
    actual_hash = hashlib.sha256(nonce.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(expected_hash, actual_hash):
        raise ValueError("Verification nonce did not match")
    if session.get("project_root") != str(root) or session.get("platform") != platform:
        raise ValueError("Verification session project or platform did not match")
    if datetime.fromisoformat(session["expires_at"]) <= _now():
        raise ValueError("Verification session expired")
    if session.get("status") != "pending" or result_path.exists():
        raise ValueError("Verification nonce has already been used")

    claim = sessions / f"{session_id}.claimed"
    try:
        descriptor = os.open(str(claim), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ValueError("Verification nonce is already being used") from exc
    os.close(descriptor)

    scratch = workspaces / session_id
    try:
        scratch.mkdir(parents=True, exist_ok=False)
        memory_value = f"fiola temporary integration probe {session_id} {nonce}"
        memory_add(scratch, memory_value, "integration_probe", "temporary_probe", "confirmed")
        memory_hits = memory_search(scratch, nonce, "integration_probe", 5)
        memory_ok = any(nonce in row.get("content", "") for row in memory_hits)
        skills, agents = _catalog_checks(root, platform)
        context = inspect_project(root)
        integration = _integration_check(root, platform)
        identity = _client_identity(platform, client_info)
        checks = {
            "fiola_version": {"status": "PASS", "version": __version__},
            "mcp_connection": {"status": "PASS", "server": "fiola-mcp", "client_info_received": bool(client_info)},
            "memory_availability": {"status": "PASS" if memory_ok else "FAIL", "test_scope": "temporary_workspace",
                                    "temporary_round_trip": memory_ok, "user_memory_written": False},
            "skills_registry": skills,
            "agents_registry": agents,
            "project_context": {"status": "PASS", "root": context["root"], "file_count": context["file_count"],
                                "languages": context["languages"], "manifests": context["manifests"]},
            "platform_identity": identity,
            "integration_status": integration,
        }
        blocking = any(item["status"] in {"FAIL", "BLOCKED"} for item in checks.values())
        status = "BLOCKED" if any(item["status"] == "BLOCKED" for item in checks.values()) else ("FAIL" if blocking else "PASS")
        result = {"status": status, "session_id": session_id, "nonce_verified": True, "nonce": nonce,
                  "platform": platform, "created_at": session["created_at"], "verified_at": _stamp(_now()),
                  "checks": checks, "memory_workspace_removed": False}
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        session["status"] = "consumed"
        session["consumed_at"] = result["verified_at"]
        session_path.write_text(json.dumps(session, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        claim.unlink(missing_ok=True)
        if result_path.is_file():
            try:
                result = json.loads(result_path.read_text(encoding="utf-8"))
                result["memory_workspace_removed"] = not scratch.exists()
                result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except (OSError, json.JSONDecodeError):
                pass
    result["memory_workspace_removed"] = not scratch.exists()
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {**result, "result_path": str(result_path)}


def read_probe_result(root: Path, session_id: str, nonce: str) -> dict[str, Any] | None:
    if not re.fullmatch(r"[a-f0-9]{32}", session_id):
        raise ValueError("Invalid verification session ID")
    sessions, results, _ = _paths(root.resolve())
    session_path = sessions / f"{session_id}.json"
    result_path = results / f"{session_id}.json"
    if not session_path.is_file():
        raise ValueError("Verification session not found")
    session = json.loads(session_path.read_text(encoding="utf-8"))
    actual_hash = hashlib.sha256(nonce.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(str(session.get("nonce_sha256", "")), actual_hash):
        raise ValueError("Verification nonce did not match")
    if not result_path.is_file():
        return None
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if result.get("nonce_verified") is not True or result.get("nonce") != nonce or result.get("session_id") != session_id:
        raise ValueError("Saved verification result does not match this nonce/session")
    return result
