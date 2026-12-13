"""Deterministic, read-only project/tool discovery for model handoff."""
from __future__ import annotations

import json
import shutil
try:
    import tomllib
except ImportError:  # Python 3.10 uses Fiola's declared tomli compatibility dependency.
    import tomli as tomllib
from pathlib import Path
from typing import Any


TOOL_COMMANDS = {
    "git": "git", "ripgrep": "rg", "python": "python", "pytest": "pytest",
    "ruff": "ruff", "mypy": "mypy", "eslint": "eslint", "typescript": "tsc",
    "npm": "npm", "pnpm": "pnpm", "playwright": "playwright", "go": "go",
    "cargo": "cargo", "docker": "docker",
}


def discover_toolkit(root: Path) -> dict[str, Any]:
    """Report local tools and safe test/lint candidates; never executes project scripts."""
    root = root.resolve()
    tools = {name: shutil.which(command) for name, command in TOOL_COMMANDS.items()}
    checks: list[dict[str, str]] = []
    package_json = root / "package.json"
    if package_json.is_file():
        try:
            data = json.loads(package_json.read_text(encoding="utf-8"))
            for name in ("test", "lint", "typecheck", "format"):
                command = (data.get("scripts") or {}).get(name)
                if command:
                    checks.append({"kind": name, "manager": "npm_or_project_manager", "candidate_command": f"npm run {name}",
                                   "project_script_present": True,
                                   "executed": False, "requires_sandbox_and_approval": True})
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace")[:1_000_000])
            if "pytest" in data.get("tool", {}):
                checks.append({"kind": "test", "manager": "python", "candidate_command": "python -m pytest",
                               "project_script_present": True, "executed": False, "requires_sandbox_and_approval": True})
            if (root / "tests").is_dir() and not any(row["kind"] == "test" for row in checks):
                checks.append({"kind": "test", "manager": "python", "candidate_command": "python -m unittest discover -s tests -v",
                               "project_script_present": True, "executed": False, "requires_sandbox_and_approval": True})
        except (OSError, ValueError):
            pass
    if (root / "go.mod").is_file():
        checks.append({"kind": "test", "manager": "go", "candidate_command": "go test ./...",
                       "project_script_present": True, "executed": False, "requires_sandbox_and_approval": True})
    if (root / "Cargo.toml").is_file():
        checks.append({"kind": "test", "manager": "cargo", "candidate_command": "cargo test",
                       "project_script_present": True, "executed": False, "requires_sandbox_and_approval": True})
    deterministic = ["bounded file inventory", "SHA-256 index and metadata invalidation", "Python AST import/symbol extraction", "Git working-tree status"]
    return {"tools_available": tools, "deterministic_capabilities": deterministic,
            "candidate_checks": checks, "execution_policy": "discovery only; project commands are not run by Fiola automatically",
            "external_skill_scripts_executed": False}

