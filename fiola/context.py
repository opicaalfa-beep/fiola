"""Incremental project context, relevance selection, and honest token estimates."""
from __future__ import annotations

import hashlib
import ast
import json
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any


SCHEMA = 1
DEFAULT_CONTEXT_BUDGET = 2_400
DEFAULT_AGENT_BUDGET = 8_000
DEFAULT_FILE_LIMIT = 18
SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".cs", ".php", ".rb", ".swift", ".kt", ".vue", ".svelte"}
MANIFESTS = ("pyproject.toml", "package.json", "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "composer.json", "requirements.txt", "Dockerfile", "docker-compose.yml")
GUIDANCE = ("AGENTS.md", "README.md", "CLAUDE.md", "GEMINI.md", "CONTRIBUTING.md")
DOMAIN_WORDS = {"admin", "api", "backend", "frontend", "web", "mobile", "auth", "billing", "payments", "analytics", "integrations", "workers", "services", "packages", "modules", "features"}
INTEGRATION_WORDS = ("integration", "integrations", "mcp", "playwright", "stripe", "paypal", "oauth", "auth0", "firebase", "supabase", "redis", "kafka", "rabbitmq", "celery", "grpc", "graphql", "aws", "azure", "gcp", "sentry", "twilio", "sendgrid", "openai", "anthropic")
COMPLEXITY_WORDS = ("multi-tenant", "multitenant", "microservice", "event-driven", "real-time", "realtime", "high availability", "compliance", "payments", "workflow engine", "distributed", "enterprise")
STOP_WORDS = {"the", "and", "for", "with", "from", "into", "this", "that", "when", "what", "where", "how", "add", "make", "update", "fix", "build", "create", "implement", "project", "existing", "please", "task", "user", "file", "files"}


def estimate_tokens(text: str) -> int:
    """A rough UTF-8 byte/4 estimate, never represented as provider usage."""
    return math.ceil(len(text.encode("utf-8")) / 4)


def resolve_context_budgets(project_scale: str, task: str = "", *,
                            base_shared: int = DEFAULT_CONTEXT_BUDGET,
                            base_agent: int = DEFAULT_AGENT_BUDGET) -> dict[str, Any]:
    """Expand default context budgets with project complexity; explicit fixed budgets bypass this."""
    scale = project_scale.casefold()
    factor = {"small": 1.0, "medium": 1.5, "large": 2.5, "enterprise": 4.0}.get(scale, 1.0)
    sensitive_terms = ("security", "payment", "personal data", "multi-tenant", "migration", "compliance")
    sensitive = any(term in task.casefold() for term in sensitive_terms)
    if sensitive:
        factor = max(factor, 1.5) * 1.25
    shared = min(50_000, max(100, int(round(base_shared * factor))))
    agent = min(100_000, max(100, int(round(base_agent * factor))))
    return {"project_scale": scale, "sensitive_task": sensitive, "multiplier": factor,
            "shared_context_token_budget_estimate": shared,
            "agent_context_token_budget_estimate": agent,
            "basis": "Fiola default budgets scaled by architecture complexity; provider usage is not known"}


def _configured_budget_strategy(root: Path) -> str:
    try:
        raw = json.loads((root / ".fiola" / "config.json").read_text(encoding="utf-8"))
        return str(raw.get("context", {}).get("budget_strategy", "dynamic"))
    except (OSError, json.JSONDecodeError, AttributeError):
        return "dynamic"


def _tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-zA-Z0-9_+-]{2,}", text.casefold()) if word not in STOP_WORDS}


def architecture_guidance(scale: str) -> str:
    return {
        "small": "Use a compact, coherent structure with clear module responsibilities. Avoid adding layers without a demonstrated need.",
        "medium": "Organize by domain/feature. Keep API routes, schemas, services, data access, frontend pages/components/API clients, and tests in clear responsibility-based modules.",
        "large": "Plan explicit domain boundaries before editing. Separate backend routes/models/schemas/services/repositories/config/security; frontend pages/features/hooks/API/types/styles; and admin surfaces. Group tests by domain and share only stable contracts.",
        "enterprise": "Produce an architecture plan before implementation. Define bounded contexts, ownership, service/API contracts, identity and data boundaries, integration failure modes, observability, and migration strategy. Keep admin/customer apps separate and shared packages intentionally versioned.",
    }[scale]


def classify_project(*, domain_count: int, integration_count: int, dependency_count: int,
                     deployment_count: int, task: str = "", component_count: int = 0,
                     security_component_count: int = 0) -> dict[str, Any]:
    """Classify by architectural complexity; file count is intentionally excluded."""
    task_lower = task.casefold()
    complexity_signals = sorted(word for word in COMPLEXITY_WORDS if word in task_lower)
    score = (domain_count * 2 + integration_count * 2 + min(dependency_count // 10, 4) +
             deployment_count * 2 + len(complexity_signals) * 2 + min(component_count, 8) +
             min(security_component_count, 2) * 2)
    if score >= 22:
        scale = "enterprise"
    elif score >= 13:
        scale = "large"
    elif score >= 6:
        scale = "medium"
    else:
        scale = "small"
    return {"scale": scale, "complexity_score": score,
            "signals": {"functional_domains": domain_count, "external_integrations": integration_count,
                        "dependencies": dependency_count, "deployment_components": deployment_count,
                        "source_components": component_count, "security_or_permission_components": security_component_count,
                        "task_complexity": complexity_signals},
            "basis": "Functional domains, integrations inferred from manifests/source paths/imports, bounded source-component structure, permission/security components, dependency breadth, deployment components, and task complexity; raw file count is contextual metadata only."}


def _read_cache(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if value.get("schema") == SCHEMA else {}
    except (OSError, json.JSONDecodeError, AttributeError):
        return {}


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    lines = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(128 * 1024), b""):
            digest.update(chunk)
            lines += chunk.count(b"\n")
    return digest.hexdigest(), lines + 1


def _python_metadata(path: Path, root: Path) -> dict[str, Any]:
    """Extract bounded import and symbol metadata without executing project code."""
    try:
        if path.stat().st_size > 1_000_000:
            return {"imports": [], "symbols": [], "ast_status": "skipped_size_limit"}
        text = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(text, filename=str(path))
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level:
                    rel = path.relative_to(root).with_suffix("").parts
                    package = rel if rel[-1] == "__init__" else rel[:-1]
                    base = package[:max(0, len(package) - node.level + 1)]
                    module = ".".join((*base, module))
                if module:
                    imports.append(module)
        symbols = [node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        return {"imports": sorted(set(imports))[:250], "symbols": sorted(set(symbols))[:500], "ast_status": "parsed"}
    except (OSError, SyntaxError, UnicodeError, ValueError):
        return {"imports": [], "symbols": [], "ast_status": "unavailable"}


def _git_changed_paths(root: Path) -> list[str]:
    try:
        result = subprocess.run(["git", "status", "--porcelain", "--untracked-files=normal"], cwd=root,
                                capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode:
        return []
    paths = []
    for line in result.stdout.splitlines():
        value = line[3:].strip().strip('"')
        if " -> " in value:
            value = value.split(" -> ", 1)[1]
        if value and not value.startswith(".fiola/"):
            paths.append(value.replace("\\", "/"))
    return paths


def _manifest_facts(root: Path) -> tuple[list[str], int, list[str], int]:
    manifests = [name for name in MANIFESTS if (root / name).is_file()]
    dependency_names: set[str] = set()
    integration_hints: set[str] = set()
    for name in manifests:
        path = root / name
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:1_000_000]
        except OSError:
            continue
        if name == "package.json":
            try:
                data = json.loads(text)
                dependency_names.update((data.get("dependencies") or {}).keys())
                dependency_names.update((data.get("devDependencies") or {}).keys())
            except (json.JSONDecodeError, AttributeError):
                pass
        elif name == "pyproject.toml":
            try:
                try:
                    import tomllib
                except ImportError:  # Python 3.10 uses Fiola's declared tomli compatibility dependency.
                    import tomli as tomllib
                data = tomllib.loads(text)
                deps = data.get("project", {}).get("dependencies", [])
                dependency_names.update(re.split(r"[<>=!~\[]", str(dep), 1)[0].strip().casefold() for dep in deps)
            except (ValueError, ImportError, AttributeError):
                pass
        elif name == "requirements.txt":
            dependency_names.update(line.split("#", 1)[0].split(";", 1)[0].split("[", 1)[0].split("=", 1)[0].split(">", 1)[0].strip().casefold() for line in text.splitlines() if line.strip() and not line.lstrip().startswith(("#", "-")))
        for integration in INTEGRATION_WORDS:
            if re.search(rf"(?<![a-z0-9]){re.escape(integration)}(?![a-z0-9])", text, re.I):
                integration_hints.add(integration)
    deployment_count = sum(1 for name in ("Dockerfile", "docker-compose.yml", "compose.yml", "k8s", "helm", "terraform", "infra") if (root / name).exists())
    return manifests, len(dependency_names), sorted(integration_hints), deployment_count


def _source_complexity_facts(entries: dict[str, dict[str, Any]]) -> tuple[int, int, set[str], int]:
    """Summarize code-bearing component structure, excluding tests and support trees."""
    ignored = {"test", "tests", "spec", "specs", "scripts", "examples", "fixtures", "vendor", "data", "migrations"}
    source_rows = []
    for relative, entry in entries.items():
        parts = Path(relative).parts
        if Path(relative).suffix.lower() not in SOURCE_SUFFIXES or any(part.casefold() in ignored for part in parts[:-1]):
            continue
        source_rows.append((relative, entry))
    source_dirs = {Path(relative).parent.as_posix() for relative, _ in source_rows}
    component_count = min(12, len(source_dirs) + min(4, len(source_rows) // 5))
    integration_hints: set[str] = set()
    security_components: set[str] = set()
    for relative, entry in source_rows:
        evidence = " ".join((relative, *entry.get("imports", []), *entry.get("symbols", []))).casefold().replace("_", " ").replace("-", " ")
        for marker in INTEGRATION_WORDS:
            if re.search(rf"(?<![a-z0-9]){re.escape(marker)}(?![a-z0-9])", evidence):
                integration_hints.add(marker)
        if re.search(r"\b(auth|authorization|permission|permissions|rbac|identity|role|roles|security)\b", evidence):
            security_components.add(Path(relative).parent.as_posix())
    return component_count, len(security_components), integration_hints, len(source_rows)


def build_project_context(root: Path, task: str = "", *, context_budget_tokens: int | None = None,
                          max_selected_files: int | None = None, force_refresh: bool = False) -> dict[str, Any]:
    """Create/update an incremental metadata cache and select task-relevant paths."""
    from .core import LANGUAGES, SKIP_DIRS, load_config, walk_files

    root = root.resolve()
    config = load_config(root)
    settings = config.get("context", {})
    analysis = config.get("analysis", {})
    scan_limit = max(1, min(int(analysis.get("max_files", 20_000)), 100_000))
    file_limit = max_selected_files or int(settings.get("max_selected_files", DEFAULT_FILE_LIMIT))
    file_limit = max(1, min(file_limit, 100))
    budget = context_budget_tokens or int(settings.get("context_token_budget", DEFAULT_CONTEXT_BUDGET))
    cache_path = root / ".fiola" / "cache" / "project-index.json"
    old = {} if force_refresh else _read_cache(cache_path)
    old_files = old.get("files", {})
    paths = walk_files(root, limit=scan_limit, excluded=set(analysis.get("exclude_directories", SKIP_DIRS)))
    entries: dict[str, dict[str, Any]] = {}
    hashed = 0
    changed: list[str] = []
    language_counts: dict[str, int] = {}
    source_directories: set[str] = set()
    domains: set[str] = set()
    for path in paths:
        try:
            stat = path.stat()
            relative = path.relative_to(root).as_posix()
            previous = old_files.get(relative, {})
            signature = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
            if not force_refresh and previous.get("size") == stat.st_size and previous.get("mtime_ns") == stat.st_mtime_ns:
                entry = {**signature, "sha256": previous.get("sha256", ""), "lines": previous.get("lines", 0)}
            else:
                digest, lines = _hash_file(path)
                entry = {**signature, "sha256": digest, "lines": lines}
                hashed += 1
                if relative in old_files or old_files:
                    changed.append(relative)
            if path.suffix.lower() == ".py" and "imports" not in entry:
                entry.update(_python_metadata(path, root))
            entries[relative] = entry
            language = LANGUAGES.get(path.suffix.lower())
            if language:
                language_counts[language] = language_counts.get(language, 0) + 1
            if path.suffix.lower() in SOURCE_SUFFIXES and path.parent != root:
                first = path.relative_to(root).parts[0]
                source_directories.add(first)
                for segment in path.relative_to(root).parts[:-1]:
                    if segment.casefold() in DOMAIN_WORDS:
                        domains.add(segment.casefold())
        except OSError:
            continue
    deleted = sorted(set(old_files) - set(entries))
    manifests, dependency_count, integration_hints, deployment_count = _manifest_facts(root)
    component_count, security_component_count, code_integrations, source_module_count = _source_complexity_facts(entries)
    integration_hints = sorted(set(integration_hints) | code_integrations)
    top_entries = sorted(path.name for path in root.iterdir() if path.name not in SKIP_DIRS and not path.is_symlink()) if root.is_dir() else []
    task_lower = task.casefold()
    profile = classify_project(domain_count=len(domains), integration_count=len(integration_hints),
                               dependency_count=dependency_count, deployment_count=deployment_count, task=task,
                               component_count=component_count, security_component_count=security_component_count)
    guidance = architecture_guidance(profile["scale"])
    task_terms = _tokens(task)
    changed_set = set(changed)
    git_changed = set(_git_changed_paths(root))
    essential_names = set(GUIDANCE) | set(MANIFESTS)
    candidates: list[tuple[int, str, list[str]]] = []
    module_paths: dict[str, str] = {}
    for relative in entries:
        if not relative.casefold().endswith(".py"):
            continue
        parts = list(Path(relative).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        aliases = [".".join(parts)]
        if parts and parts[0].casefold() in {"src", "app", "lib"}:
            aliases.append(".".join(parts[1:]))
        for alias in aliases:
            if alias:
                module_paths[alias] = relative
    import_edges: dict[str, set[str]] = {relative: set() for relative in entries}
    importers: dict[str, set[str]] = {relative: set() for relative in entries}
    for relative, entry in entries.items():
        path = root / relative
        name_tokens = _tokens(relative.replace("/", " ").replace("_", " ").replace("-", " "))
        symbol_terms = _tokens(" ".join(entry.get("symbols", [])))
        score = 0
        reasons = []
        if "/" not in relative and path.name in essential_names:
            score += 30; reasons.append("root guidance/manifest")
        if relative in changed_set:
            score += 12; reasons.append("Fiola index detected changed file")
        if relative in git_changed:
            score += 18; reasons.append("Git working-tree change")
        path_matches = task_terms & name_tokens
        symbol_matches = task_terms & symbol_terms
        score += 5 * len(path_matches)
        score += 3 * len(symbol_matches)
        if path_matches: reasons.append("task/path terms: " + ",".join(sorted(path_matches)))
        if symbol_matches: reasons.append("task/Python symbols: " + ",".join(sorted(symbol_matches)))
        if task_terms and any(term in path.name.casefold() for term in task_terms):
            score += 3
        if any(word in task_lower for word in ("test", "verify", "quality")) and re.search(r"(^|/)(tests?|spec)(/|$)", relative, re.I):
            score += 8; reasons.append("test folder relevant to verification task")
        if not task_terms and path.suffix.lower() in SOURCE_SUFFIXES:
            score += 1
        if score > 0:
            candidates.append((score, relative, reasons))
        if path.suffix.lower() == ".py":
            for imported in entry.get("imports", []):
                dependency = module_paths.get(imported)
                if dependency and dependency != relative:
                    import_edges[relative].add(dependency)
                    importers[dependency].add(relative)
    candidates.sort(key=lambda row: (-row[0], row[1]))
    selected_reasons: dict[str, list[str]] = {relative: reasons for _, relative, reasons in candidates[:file_limit]}
    primary = list(selected_reasons)
    for relative in primary:
        for dependency in sorted(import_edges.get(relative, set())):
            selected_reasons.setdefault(dependency, []).append(f"Python import dependency of {relative}")
        for importer in sorted(importers.get(relative, set())):
            selected_reasons.setdefault(importer, []).append(f"Python module imports selected file {relative}")
        stem = Path(relative).stem.casefold()
        if stem and len(stem) >= 3:
            for candidate in entries:
                candidate_stem = Path(candidate).stem.casefold()
                if candidate != relative and re.search(r"(^|/)(tests?|spec)(/|$)", candidate, re.I) and stem in candidate_stem:
                    selected_reasons.setdefault(candidate, []).append(f"related test for {relative}")
    # Dependencies, call sites and tests are evidence-relevant even when filenames do not match task words.
    selected = list(selected_reasons)[:min(100, file_limit + 12)]
    line_warning = int(settings.get("file_line_warning", 400))
    oversized = [{"path": relative, "lines": entry["lines"]} for relative, entry in entries.items()
                 if (root / relative).suffix.lower() in SOURCE_SUFFIXES and entry.get("lines", 0) > line_warning]
    snapshot = {
        "schema": SCHEMA, "root": str(root), "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "files": entries, "file_count": len(entries), "languages": dict(sorted(language_counts.items())),
        "manifests": manifests, "dependency_count": dependency_count, "integration_hints": integration_hints,
        "deployment_components": deployment_count, "top_level_entries": top_entries,
        "source_directories": sorted(source_directories), "domains": sorted(domains),
        "source_module_count": source_module_count, "source_component_count": component_count,
        "security_component_count": security_component_count,
        "project_profile": profile,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = cache_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(cache_path)
    summary = {
        "project_scale": profile["scale"], "complexity_score": profile["complexity_score"], "classification_basis": profile["basis"],
        "file_count": len(entries), "languages": snapshot["languages"], "manifests": manifests,
        "functional_domains": sorted(domains), "external_integration_hints": integration_hints,
        "dependency_count": dependency_count, "deployment_components": deployment_count,
        "source_module_count": source_module_count, "source_component_count": component_count,
        "security_component_count": security_component_count,
        "architecture_guidance": guidance, "selected_files": selected,
        "selection_manifest": [{"path": relative, "reasons": list(dict.fromkeys(selected_reasons[relative])),
                                "sha256": entries[relative].get("sha256"), "size_bytes": entries[relative].get("size"),
                                "estimated_tokens_utf8_div4_not_actual": math.ceil(entries[relative].get("size", 0) / 4),
                                "ast_status": entries[relative].get("ast_status")}
                               for relative in selected],
        "dependency_file_count": sum(len(values) for values in import_edges.values()),
        "git_changed_files": sorted(git_changed)[:50],
        "changed_files": changed[:20], "deleted_files": deleted[:20],
        "large_file_warnings": sorted(oversized, key=lambda row: (-row["lines"], row["path"]))[:20],
        "cache": {"path": str(cache_path.relative_to(root)).replace(os.sep, "/"), "status": "hit" if old_files and not hashed and not deleted else "refreshed",
                  "files_scanned": len(paths), "files_hashed": hashed, "incremental": bool(old_files) and hashed < len(paths)},
        "context_budget_tokens_estimate": budget,
    }
    summary["estimated_context_tokens"] = estimate_tokens(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return summary


def prepare_task_context(root: Path, task: str, *, context_token_budget: int | None = None,
                         include_memory: bool = True) -> dict[str, Any]:
    """Build shared per-task context once so team members reuse one inventory/search."""
    from .configuration import get_config
    from .memory import search as memory_search
    from .research import search as research_search

    root = root.resolve()
    config = get_config("project", root)
    context_settings = config.get("context", {})
    base_shared = int(context_settings.get("context_token_budget", DEFAULT_CONTEXT_BUDGET))
    project = build_project_context(root, task, context_budget_tokens=context_token_budget or base_shared)
    dynamic = resolve_context_budgets(project["project_scale"], task, base_shared=base_shared,
                                      base_agent=int(context_settings.get("agent_context_token_budget", DEFAULT_AGENT_BUDGET)))
    if context_token_budget is not None:
        effective_budget = context_token_budget
        budget_source = "explicit task invocation"
    elif _configured_budget_strategy(root) == "fixed":
        effective_budget = base_shared
        budget_source = "explicit Fiola fixed configuration"
    else:
        effective_budget = dynamic["shared_context_token_budget_estimate"]
        budget_source = "dynamic project scale"
    project["context_budget_tokens_estimate"] = effective_budget
    project_memories = memory_search(root, task[:120], limit=4) if include_memory else []
    global_enabled = get_config("project", root).get("memory", {}).get("global_enabled", True)
    global_memories = memory_search(Path.home(), task[:120], limit=3) if include_memory and global_enabled else []
    reusable_research = research_search(root, task, limit=3) if include_memory else []
    from .execution import discover_toolkit
    execution_toolkit = discover_toolkit(root)
    # Deduplicate exact memories and never transfer more than a concise excerpt.
    seen: set[tuple[str, str]] = set()
    def compact(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
        result = []
        for row in rows:
            key = (str(row.get("category", "")), str(row.get("content", "")))
            if key in seen:
                continue
            seen.add(key)
            result.append({"category": key[0], "content": key[1][:500], "source": str(row.get("source", "unknown"))[:120],
                           "confidence": str(row.get("confidence", "unknown"))[:40]})
        return result
    compact_research = [{"query": row["query"][:300], "summary": row["summary"][:1200],
                         "sources": row["sources"][:5], "verified_at": row["verified_at"],
                         "expires_at": row["expires_at"], "content_hash": row["content_hash"]}
                        for row in reusable_research]
    packet = {"project": project, "project_memory": compact(project_memories),
              "global_preferences": compact(global_memories), "global_memory_enabled": global_enabled,
              "reusable_research": compact_research,
              "execution_toolkit": execution_toolkit,
              "policy": maintainability_policy(),
              "context_budget_plan": {**dynamic, "shared_budget_source": budget_source,
                                      "effective_shared_budget": effective_budget}}
    from .design import design_context_for_task
    design_context = design_context_for_task(task)
    if design_context is not None:
        # The global library is opt-in by existence. This keeps normal context
        # preparation read-only and avoids creating user-data directories for
        # projects that have never initialized the library.
        from .visual_library import library_root, search as search_visual_library
        visual_root = library_root()
        if (visual_root / "library.sqlite3").is_file():
            references = search_visual_library(visual_root, task, limit=3)
            if references:
                design_context["visual_library_references"] = references
                design_context["visual_library_policy"] = (
                    "Only individually rights-verified local assets are returned. "
                    "Reference images are not attached or transmitted automatically; "
                    "vision review requires an explicit image-capable workflow."
                )
        packet["design_knowledge"] = design_context
    packet, shared_metrics = fit_context_packet(packet, effective_budget)
    packet["shared_context_budget"] = shared_metrics
    packet["estimated_tokens"] = shared_metrics["estimated_tokens_after_trim"]
    return packet


def maintainability_policy() -> list[str]:
    return [
        "Preserve the repository's established conventions; make the smallest coherent change and leave unrelated structure untouched.",
        "Use consistent descriptive names, standard formatting, focused files with one cohesive responsibility, and tests organized by feature/domain.",
        "Do not add secrets. Add or update .env.example only when environment variables are needed; keep README setup and verification accurate.",
        "For existing source files over 400 lines, assess whether the requested change warrants a responsibility-based split; over 800 lines requires an explicit review note. Generated files and migrations may be exceptions.",
        "For medium/large/enterprise projects, present module boundaries, API contracts, data ownership, and test strategy in the plan before implementation.",
    ]


def fit_context_packet(packet: dict[str, Any], budget_tokens: int | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Trim only optional context; never truncate the user task or role instructions."""
    value = json.loads(json.dumps(packet, ensure_ascii=False))
    original = estimate_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    budget = max(100, int(budget_tokens)) if budget_tokens is not None else None
    project = value.get("project", {})
    files = list(project.get("selected_files", []))
    while budget and estimate_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) > budget and files:
        files.pop()
        project["selected_files"] = files
        if isinstance(project.get("selection_manifest"), list):
            allowed = set(files)
            project["selection_manifest"] = [row for row in project["selection_manifest"] if row.get("path") in allowed]
    for key in ("global_preferences", "project_memory"):
        rows = value.get(key, [])
        while budget and estimate_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) > budget and rows:
            rows.pop()
        value[key] = rows
    research = value.get("reusable_research", [])
    while budget and estimate_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) > budget and research:
        research.pop()
    value["reusable_research"] = research
    skills = value.get("selected_skills", [])
    # Preserve the highest-ranked skill; omit lower-ranked bodies before core task context.
    while budget and estimate_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) > budget and len(skills) > 1:
        skills.pop()
    value["selected_skills"] = skills
    estimate = estimate_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    metrics = {"estimated_tokens_before_trim": original, "estimated_tokens_after_trim": estimate,
               "budget_tokens": budget, "files_selected_after_trim": len(files),
               "over_budget": bool(budget and estimate > budget), "method": "utf8_bytes_divided_by_4_estimate"}
    return value, metrics
