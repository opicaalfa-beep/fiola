"""Portable workflow and project-inspection primitives for Fiola."""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .memory import connect, scrub

SKIP_DIRS = {".git", ".fiola", ".venv", "venv", "node_modules", "dist", "build", "__pycache__", ".next", "target"}
SAFE_ENV_EXAMPLES = {".env.example", ".env.sample"}
SENSITIVE_FILENAMES = {"id_rsa", "id_ed25519", "credentials.json", "secrets.json", "service-account.json"}
LANGUAGES = {".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript/React", ".ts": "TypeScript", ".tsx": "TypeScript/React", ".go": "Go", ".rs": "Rust", ".java": "Java", ".cs": "C#", ".php": "PHP", ".rb": "Ruby", ".swift": "Swift", ".kt": "Kotlin", ".html": "HTML", ".css": "CSS", ".sql": "SQL"}


def is_sensitive_file(path: Path) -> bool:
    name = path.name.casefold()
    return (name.startswith(".env") and name not in SAFE_ENV_EXAMPLES
            or name in SENSITIVE_FILENAMES
            or name.startswith("secrets.") and not name.endswith((".example", ".sample"))
            or path.suffix.casefold() in {".pem", ".p12", ".pfx"}
            or name.endswith(".key"))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_config(root: Path) -> dict[str, Any]:
    defaults_path = Path(__file__).resolve().parent / "data" / "defaults.json"
    defaults = json.loads(defaults_path.read_text(encoding="utf-8")) if defaults_path.exists() else {"schema": 1}
    local = root / ".fiola" / "config.json"
    if local.exists():
        override = json.loads(local.read_text(encoding="utf-8"))
        def merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
            result=dict(base)
            for key,value in extra.items():
                if isinstance(value,dict) and isinstance(result.get(key),dict):result[key]=merge(result[key],value)
                else:result[key]=value
            return result
        defaults=merge(defaults,override)
    return defaults


def ensure_project(root: Path, name: str | None = None) -> Path:
    base = root / ".fiola"
    base.mkdir(exist_ok=True)
    (base / "runs").mkdir(exist_ok=True)
    (base / "reports").mkdir(exist_ok=True)
    config = base / "config.json"
    if not config.exists():
        defaults_path = Path(__file__).resolve().parent / "data" / "defaults.json"
        if defaults_path.exists(): config.write_text(defaults_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    config = base / "project.json"
    if not config.exists():
        config.write_text(json.dumps({"name": name or root.name, "created_at": now(), "schema": 1}, indent=2) + "\n", encoding="utf-8")
    elif name:
        data = json.loads(config.read_text(encoding="utf-8")); data["name"] = name
        config.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    connect(root).close()
    return base


def safe_id(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:32] or "work"


def start_run(root: Path, kind: str, request: str, target: str | None = None) -> tuple[str, Path]:
    base = ensure_project(root)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run_id = f"{stamp}-{safe_id(kind)}"
    run_dir = base / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    state = {"id": run_id, "kind": kind, "request": scrub(request), "target": target,
             "status": "in_progress", "created_at": now(), "completed_at": None, "artifacts": []}
    (run_dir / "state.json").write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return run_id, run_dir


def finish_run(root: Path, run_dir: Path, artifact: Path, status: str = "ready_for_agent") -> None:
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["status"] = status; state["completed_at"] = now()
    state["artifacts"].append(str(artifact.relative_to(root)).replace(os.sep, "/"))
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def walk_files(root: Path, limit: int = 20000, excluded: set[str] | None = None) -> list[Path]:
    result = []
    excluded = excluded or SKIP_DIRS
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in excluded and not d.startswith("."))
        for name in sorted(files):
            p = Path(current) / name
            if p.is_symlink():
                continue
            if is_sensitive_file(p): continue
            result.append(p)
            if len(result) >= limit:
                return result
    return result


def inspect_project(root: Path) -> dict[str, Any]:
    config = load_config(root)
    analysis = config.get("analysis", {})
    excluded = set(analysis.get("exclude_directories", SKIP_DIRS))
    limit = max(1, min(int(analysis.get("max_files", 20000)), 1000000))
    files = walk_files(root, limit=limit, excluded=excluded)
    counts: dict[str, int] = {}
    for p in files:
        lang = LANGUAGES.get(p.suffix.lower())
        if lang: counts[lang] = counts.get(lang, 0) + 1
    manifests = ["pyproject.toml", "package.json", "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "composer.json", "requirements.txt", "Dockerfile", "docker-compose.yml"]
    found = [m for m in manifests if (root / m).exists()]
    docs = [n for n in ("README.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md") if (root / n).exists()]
    git = None
    try:
        proc = subprocess.run(["git", "status", "--short", "--branch"], cwd=root, capture_output=True, text=True, timeout=5)
        git = proc.stdout.strip() if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"root": str(root), "file_count": len(files), "languages": dict(sorted(counts.items(), key=lambda x: (-x[1], x[0]))),
            "manifests": found, "guidance_files": docs, "git_status": git,
            "sample_files": [str(p.relative_to(root)).replace(os.sep, "/") for p in files[:80]],
            "truncated": len(files) >= limit}


def markdown_report(title: str, sections: list[tuple[str, str]]) -> str:
    output = [f"# {title}", "", f"Generated by Fiola at {now()} (UTC).", ""]
    for heading, body in sections:
        output.extend([f"## {heading}", "", body.strip(), ""])
    return "\n".join(output)


def create_work(root: Path, kind: str, request: str, target: Path | None = None) -> tuple[str, Path, Path]:
    root = root.resolve(); target = target.resolve() if target else root
    ensure_project(root)
    if target.is_dir():
        from .context import GUIDANCE as CONTEXT_GUIDANCE, build_project_context
        context = build_project_context(target, request)
        data = {"root": str(target), "file_count": context["file_count"], "languages": context["languages"],
                "manifests": context["manifests"], "guidance_files": [name for name in CONTEXT_GUIDANCE if (target / name).is_file()],
                "selected_files": context["selected_files"], "project_profile": context["project_scale"],
                "architecture_guidance": context["architecture_guidance"], "cache": context["cache"]}
    else:
        context = {"root": str(target), "exists": target.exists(), "selected_files": []}
        data = {"root": str(target), "exists": target.exists()}
    run_id, run_dir = start_run(root, kind, request, str(target))
    task_path = run_dir / "brief.md"
    files = "\n".join(f"- `{f}`" for f in data.get("selected_files", [])) or "- No relevant project files detected; inspect the repository selectively."
    languages = ", ".join(f"{k} ({v})" for k, v in data.get("languages", {}).items()) or "Not detected"
    detail = json.dumps(data, indent=2, ensure_ascii=False)
    workflow = {
      "new": "Product discovery → market and technology research → feature and page scope → UX flows → UI system → implementation plan → build → test → independent review.",
      "analyze": "Map the repository, trace user-facing features to APIs/data/auth, identify gaps and risks, then propose prioritized changes backed by file evidence.",
      "backend-only": "Map data models, API contracts, auth/RBAC, validation, background work, integrations, observability, and security. Implement the agreed backend scope and verify it.",
      "frontend-only": "Map routes, states, components, responsive behavior, accessibility, and API dependencies. Implement usable UI states and verify the agreed scope.",
      "redesign": "First document current journeys and pain points; then produce sitemap, flows, wireframes, design tokens, responsive specs, and implementation. Preserve required behavior.",
      "reference": "Inspect the supplied public reference using an approved browser/research tool. Record page structure, interaction, responsive behavior, visual evidence, and original URL; do not copy protected assets.",
      "feature": "Trace the current implementation and dependencies, write acceptance criteria and cross-layer impact, then implement the feature, add focused checks, and update documentation.",
      "audit": "Review architecture, correctness, accessibility, performance, dependencies and security. Validate findings, fix in-scope defects, and record evidence and any blocked checks."
    }.get(kind, "Understand, plan, implement, verify, and independently review the requested work.")
    body = markdown_report(f"Fiola {kind.replace('-', ' ').title()} Brief", [
      ("Request", scrub(request)), ("Detected project", f"- Root: `{data.get('root')}`\n- Files: {data.get('file_count', 'n/a')}\n- Languages: {languages}\n- Manifests: {', '.join(data.get('manifests', [])) or 'none detected'}"),
      ("Architecture profile", f"- Classification: **{data.get('project_profile', 'unknown')}**\n- Architecture guidance: {data.get('architecture_guidance', 'Inspect current structure before proposing modules.') }\n- The classification considers functional domains, declared integration/deployment hints and task complexity; file count is metadata, not the sole classifier."),
      ("Instructions to the coding agent", "Read the project's Fiola/agent instructions and only the specialist skills relevant to this task. Start from the selected files and inspect other files only when dependency tracing requires them. For medium/large/enterprise work, plan module boundaries, API contracts, data ownership and tests before editing. Preserve existing architecture and local changes; make the smallest coherent modification. Use descriptive names, focused responsibilities, standard formatting, maintain README/.env.example as applicable, never add secrets, and review source files above 400 lines (above 800 lines needs an explicit split/exception rationale). Write progress evidence into this run directory. Never claim a command, integration, visual review, or test passed unless you ran it and captured the result. Ask before external publication, financial actions, destructive data changes, or major irreversible decisions."),
      ("Relevant repository paths", files), ("Compact project snapshot", f"```json\n{detail}\n```"),
      ("Completion evidence", "Record files changed, commands actually run and their exit codes, manual checks, unresolved issues, and an independent review. Keep status blocked if required external credentials or user approval are missing.")])
    task_path.write_text(body, encoding="utf-8")
    finish_run(root, run_dir, task_path)
    return run_id, run_dir, task_path


def status(root: Path) -> list[dict[str, Any]]:
    base = root / ".fiola" / "runs"
    if not base.exists(): return []
    runs = []
    for f in sorted(base.glob("*/state.json"), reverse=True):
        try: runs.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError): continue
    return runs
