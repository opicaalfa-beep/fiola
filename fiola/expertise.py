"""Local skill discovery and evidence-labelled, task-aware skill selection."""
from __future__ import annotations

import hashlib
import json
import math
import posixpath
import re
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .orchestration.registry import catalog_paths

STOP = {"the", "and", "for", "with", "from", "into", "this", "that", "when", "what", "where", "how", "add", "make", "update", "fix", "build", "create", "implement", "project", "existing", "please", "task", "user", "file", "files", "use", "using", "need", "should", "must", "want", "work"}
TAG_TERMS = {
    "architecture": {"architecture", "architect", "structure", "module", "boundary", "design", "analyze", "analysis", "review", "codebase", "repository", "responsibility"},
    "backend": {"backend", "api", "server", "endpoint", "service", "route", "validation", "crud"},
    "frontend": {"frontend", "front-end", "ui", "interface", "browser", "page", "component", "responsive"},
    "database": {"database", "db", "sqlite", "postgres", "schema", "migration", "query", "persistence", "storage"},
    "testing": {"test", "tests", "testing", "qa", "verify", "verification", "acceptance", "regression"},
    "security": {"security", "auth", "authentication", "authorization", "permission", "credential", "secret", "vulnerability"},
    "ux": {"ux", "user", "journey", "usability", "flow", "research", "accessibility"},
    "design": {"design", "visual", "redesign", "style", "brand", "token"},
    "integration": {"integration", "external", "mcp", "provider", "webhook", "oauth"},
    "performance": {"performance", "latency", "optimization", "scale", "memory", "speed"},
    "deployment": {"deployment", "deploy", "release", "production", "docker", "ci", "pipeline"},
    "documentation": {"documentation", "docs", "readme", "guide", "reference"},
    "product": {"product", "discovery", "requirements", "scope", "market", "competitor"},
    "refactoring": {"refactor", "cleanup", "maintainability", "legacy", "duplication"},
}
SKILL_TAGS = {
    "accessibility": {"frontend", "ux", "testing"}, "admin-dashboard-design": {"frontend", "ux", "design", "security"},
    "anti-generic-ai-design": {"frontend", "design"}, "api-design": {"backend", "architecture", "security"},
    "authentication-authorization": {"security", "backend", "integration"}, "backend-architecture": {"backend", "architecture"},
    "backend-development": {"backend", "testing"}, "competitor-analysis": {"product", "ux"},
    "database-architecture": {"database", "backend", "architecture"}, "deep-research": {"product", "documentation"},
    "deployment-readiness": {"deployment", "security", "testing"}, "design-system": {"design", "frontend"},
    "documentation": {"documentation"}, "existing-project-analysis": {"architecture", "refactoring"},
    "external-api-integration": {"integration", "backend", "security"}, "feature-change-management": {"architecture", "product", "testing"},
    "frontend-architecture": {"frontend", "architecture", "testing"}, "performance-optimization": {"performance", "backend", "frontend"},
    "product-discovery": {"product", "ux"}, "professional-ui-design": {"frontend", "design", "ux"},
    "project-memory": {"documentation", "architecture"}, "rbac-permissions": {"security", "backend", "admin-dashboard-design"},
    "reference-website-analysis": {"ux", "design"}, "responsive-design": {"frontend", "ux", "design"},
    "security-audit": {"security", "testing"}, "testing-qa": {"testing"},
    "ui-redesign-feature-parity": {"frontend", "ux", "design", "testing"}, "ux-design": {"ux", "frontend"},
    "ux-research": {"ux", "product"}, "visual-reference-analysis": {"ux", "design"},
}


def _tokens(value: str) -> set[str]:
    return {part for part in re.findall(r"[a-z0-9+#.-]{2,}", value.casefold()) if part not in STOP}


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) != 3:
        return {}
    values = {}
    for line in parts[1].splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*?)\s*$", line)
        if match:
            values[match.group(1)] = match.group(2).strip('"\'')
    return values


def _skill_root() -> Path:
    _, path = catalog_paths()
    if path.is_dir():
        return path
    packaged = Path(__file__).resolve().parent / "data" / "skills"
    return packaged


def discover_local_skills(project_root: Path | None = None) -> list[dict[str, Any]]:
    """Index local metadata and hashes; instruction bodies are not returned at discovery level."""
    skill_root = _skill_root()
    rows = []
    for folder in sorted(p for p in skill_root.iterdir() if p.is_dir()):
        entry = folder / "SKILL.md"
        if not entry.is_file():
            continue
        text = entry.read_text(encoding="utf-8", errors="replace")
        meta = _frontmatter(text)
        body = text.split("---", 2)[-1] if meta else text
        files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
        headings = [line.lstrip("# ").strip().casefold() for line in body.splitlines() if line.startswith("#")]
        structural = sum((
            bool(meta.get("name") == folder.name and meta.get("description")),
            bool(body.strip()),
            any(h in {"procedure", "workflow", "process", "steps"} for h in headings),
            any("quality checks" in h for h in headings),
            any("deliverables" in h for h in headings),
            any(h in {"avoid", "safety", "security"} for h in headings),
        ))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        rows.append({"id": folder.name, "name": meta.get("name", folder.name),
                     "description": meta.get("description", ""), "source": "local_catalog",
                     "source_path": str(entry), "version": meta.get("version"),
                     "revision": digest, "license": meta.get("license"),
                     "compatibility": meta.get("compatibility"),
                     "size_chars": len(text), "size_bytes": len(text.encode("utf-8")),
                     "estimated_tokens_utf8_div4_not_actual": math.ceil(len(text.encode("utf-8")) / 4),
                     "resources": files[1:], "instruction_path": str(entry),
                     "structural_lint_score": structural, "performance_evidence": "unknown_not_benchmarked",
                     "last_verified": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    if project_root:
        index = project_root / ".fiola" / "cache" / "skills-index.json"
        payload = {"schema": 1, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "count": len(rows), "skills": rows}
        index.parent.mkdir(parents=True, exist_ok=True)
        temporary = index.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(index)
    return rows


def read_local_skill_resource(skill_id: str, resource_path: str, max_bytes: int = 120_000) -> dict[str, Any]:
    """Load one explicitly requested local skill resource; never executes it."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", skill_id):
        raise ValueError("Invalid local skill ID")
    normalized = resource_path.replace("\\", "/")
    parts = Path(normalized).parts
    if not normalized or normalized.startswith("/") or any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Skill resource path must be a safe relative path")
    root = _skill_root().resolve()
    folder_candidate = root / skill_id
    if folder_candidate.is_symlink():
        raise ValueError("Skill folder symlinks are not allowed")
    folder = folder_candidate.resolve()
    try:
        folder.relative_to(root)
    except ValueError as exc:
        raise ValueError("Skill folder escapes the canonical catalog") from exc
    target_candidate = folder.joinpath(*parts)
    if any(path.is_symlink() for path in (target_candidate, *target_candidate.parents) if path != folder):
        raise ValueError("Skill resource symlinks are not allowed")
    target = target_candidate.resolve()
    try:
        target.relative_to(folder)
    except ValueError as exc:
        raise ValueError("Skill resource escapes its skill folder") from exc
    if not target.is_file() or target == folder / "SKILL.md" or target.is_symlink():
        raise ValueError("Requested file is not an available supporting skill resource")
    size = target.stat().st_size
    if size > max_bytes:
        raise ValueError(f"Skill resource exceeds the {max_bytes}-byte read limit")
    content = target.read_text(encoding="utf-8", errors="replace")
    return {"skill_id": skill_id, "resource_path": normalized, "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            "size_bytes": size, "content": content, "executed": False,
            "resource_kind": "script_source_inspection_only" if re.search(r"\.(py|ps1|sh|js|mjs|cmd|bat)$", normalized, re.I) else "reference"}


def _task_tags(task: str, stage: str = "") -> set[str]:
    words = _tokens(task + " " + stage)
    tags = {tag for tag, aliases in TAG_TERMS.items() if words & aliases}
    if words & {"pytest", "unittest", "jest", "vitest", "playwright", "coverage"}:
        tags.add("testing")
    if words & {"bug", "bugfix", "defect", "regression"}:
        tags.add("testing")
    if words & {"crud", "endpoint", "route", "fastapi", "django", "flask"}:
        tags.add("backend")
    if words & {"react", "vue", "angular", "css", "html"}:
        tags.add("frontend")
    if _test_request_is_negated(task):
        tags.discard("testing")
    return tags


def _test_request_is_negated(task: str) -> bool:
    text = task.casefold()
    direct = re.search(
        r"\b(?:do not|don't|dont|never|without|no)\s+(?:(?:run|execute|write|add|perform)\s+)?(?:the\s+)?(?:project\s+)?(?:tests?|testing|pytest|unittest|jest|vitest|playwright|verification)\b",
        text)
    split_clause = re.search(r"\b(?:do not|don't|dont|never)\b.{0,50}\b(?:run|execute|write|add|perform)\b.{0,30}\b(?:tests?|testing|pytest|unittest|jest|vitest|playwright)\b", text)
    return bool(direct or split_clause)


def select_skills(task: str, agent_skills: Iterable[str] = (), project_scale: str = "small",
                  stage: str = "implementation", max_skills: int | None = None,
                  project_root: Path | None = None) -> dict[str, Any]:
    """Score skills with explicit unknown priors; select only bodies needed for this task."""
    rows = discover_local_skills(project_root)
    required = set(agent_skills)
    task_terms = _tokens(task)
    tags = _task_tags(task, stage)
    scale = project_scale.casefold()
    sensitive = bool(tags & {"security"}) or any(x in task.casefold() for x in ("payment", "personal data", "multi-tenant", "migration"))
    cap = max_skills or (6 if scale == "enterprise" or sensitive else 5 if scale == "large" else
                         4 if scale == "medium" or len(tags) >= 3 else 3)
    scored = []
    for row in rows:
        skill_id = row["id"]
        skill_terms = _tokens(skill_id.replace("-", " ") + " " + row["description"])
        declared_tags = SKILL_TAGS.get(skill_id, set())
        lexical = len(task_terms & skill_terms) / max(1, len(task_terms))
        tag_relevance = len(tags & declared_tags) / max(1, len(tags))
        relevance = min(1.0, lexical * 0.7 + tag_relevance * 0.65)
        role_fit = 1.0 if skill_id in required and (relevance >= 0.12 or not tags) else 0.0
        structural_quality = row["structural_lint_score"] / 6
        cost_efficiency = max(0.0, 1.0 - row["estimated_tokens_utf8_div4_not_actual"] / 2500)
        compatibility = 0.75 if not row["compatibility"] else 0.5
        reusability = 0.5  # no task-outcome telemetry is available yet
        security = 0.75 if declared_tags & {"security"} else 0.5
        # Quality/reliability/maintainability/performance data is not fabricated.
        weighted = (relevance * 0.50 + role_fit * 0.12 + structural_quality * 0.10 +
                    cost_efficiency * 0.08 + compatibility * 0.05 + reusability * 0.04 +
                    security * 0.04 + 0.5 * 0.05)
        reasons = []
        if tags & declared_tags: reasons.append("task_topic=" + ",".join(sorted(tags & declared_tags)))
        if task_terms & skill_terms: reasons.append("term_match=" + ",".join(sorted(task_terms & skill_terms)[:6]))
        if role_fit: reasons.append("agent_role_affinity")
        scored.append({**row, "score": round(weighted, 4), "score_dimensions": {
                           "relevance": round(relevance, 3), "structural_lint_not_outcome_quality": round(structural_quality, 3),
                           "role_affinity": role_fit, "cost_efficiency_estimate": round(cost_efficiency, 3),
                           "compatibility": compatibility, "reusability_prior_unknown": reusability,
                           "security_tag_fit": security, "reliability_unknown": None,
                           "maintainability_unknown": None, "verified_performance_unknown": None},
                       "reason": reasons or ["role default or low-cost general-purpose candidate"]})
    scored.sort(key=lambda item: (item["score"], item["id"] in required, item["id"]), reverse=True)
    eligible = [item for item in scored if item["score"] >= 0.23 and item["score_dimensions"]["relevance"] >= 0.12]
    selected: list[dict[str, Any]] = []
    # A named test runner is a direct request for QA guidance. Preserve the
    # agent's role skills, but reserve one slot for testing-qa so generic
    # backend skills cannot crowd out the testing procedure.
    explicit_testing = not _test_request_is_negated(task) and (bool(task_terms & {"pytest", "unittest", "jest", "vitest", "playwright", "coverage"}) or bool(
        re.search(r"\b(test|tests|testing|verify|verification|acceptance|regression)\b", task.casefold())
    ))
    if explicit_testing and cap > 0:
        qa = next((row for row in scored if row["id"] == "testing-qa"), None)
        if qa:
            selected.append({**qa, "reason": [*qa["reason"], "explicit_test_or_verification_request"]})
    # Greedily cover the task's distinct domains. One skill that covers several
    # requested domains beats loading multiple skills that repeat the same topic.
    covered = (set().union(*(SKILL_TAGS.get(row["id"], set()) for row in selected)) & tags) if selected else set()
    while len(selected) < cap:
        remaining = [row for row in eligible if row["id"] not in {item["id"] for item in selected}]
        gains = [(row, (tags & SKILL_TAGS.get(row["id"], set())) - covered) for row in remaining]
        gains = [(row, gain) for row, gain in gains if gain]
        if not gains:
            break
        candidate, new_topics = max(gains, key=lambda pair: (
            pair[0]["score"] + 0.14 * len(pair[1]), pair[0]["score_dimensions"]["role_affinity"], pair[0]["id"]))
        selected.append(candidate)
        covered.update(SKILL_TAGS.get(candidate["id"], set()))
    if not selected and scored:
        # Untagged or unusually worded work receives one role default, never a
        # full role skill list. Outcome data remains unknown.
        fallback = next((row for row in scored if row["id"] in required), scored[0])
        selected = [fallback]
    selected.sort(key=lambda item: (item["score"], item["id"] in required, item["id"]), reverse=True)
    # Similarity is detected and exposed. Only collapse very high-overlap candidates.
    deduplicated = []
    for candidate in selected:
        terms = _tokens(candidate["id"].replace("-", " ") + " " + candidate["description"])
        overlap = []
        duplicate = False
        for prior in deduplicated:
            prior_terms = _tokens(prior["id"].replace("-", " ") + " " + prior["description"])
            similarity = len(terms & prior_terms) / max(1, len(terms | prior_terms))
            if similarity >= 0.88:
                overlap.append({"skill_id": prior["id"], "jaccard": round(similarity, 3)})
                duplicate = True
        if not duplicate:
            candidate["near_duplicates"] = overlap
            deduplicated.append(candidate)
    chosen = []
    for row in deduplicated:
        body = Path(row["instruction_path"]).read_text(encoding="utf-8", errors="replace")
        chosen.append({**row, "instructions": body})
    return {"selected": chosen, "candidates": [{k: v for k, v in row.items() if k != "instructions"} for row in scored],
            "task_tags": sorted(tags), "project_scale": scale, "stage": stage,
            "selection_policy": "weighted_task_relevance_role_fit_structural_lint_cost_reuse_compatibility_security; explicit test requests reserve testing-qa; unmeasured outcome dimensions remain unknown",
            "max_skills": cap, "selected_estimated_tokens_not_actual": sum(r["estimated_tokens_utf8_div4_not_actual"] for r in chosen)}


def inspect_github_skill_source(repo_url: str, query: str, project_root: Path | None = None,
                                max_candidates: int = 8, timeout: int = 12) -> dict[str, Any]:
    """Inspect a few matching GitHub skills without cloning, installing or executing content."""
    parsed = urllib.parse.urlsplit(repo_url)
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if (parsed.scheme != "https" or parsed.hostname != "github.com" or parsed.username or parsed.password or
            parsed.port is not None or parsed.query or parsed.fragment or len(parts) != 2):
        raise ValueError("External skill source must be an https://github.com/owner/repository URL")
    owner, repository = parts
    repository = repository.removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+", repository):
        raise ValueError("GitHub owner and repository must be simple path components")
    api_base = f"https://api.github.com/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repository, safe='')}"

    def fetch(url: str, limit: int = 1_000_000) -> bytes:
        request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "Fiola-Skill-Auditor"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final_host = urllib.parse.urlsplit(getattr(response, "geturl", lambda: url)()).hostname
            if final_host not in {"api.github.com", "raw.githubusercontent.com", "github.com"}:
                raise ValueError("External skill read redirected outside the GitHub source allowlist")
            raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("External skill artifact exceeds the configured read limit")
        return raw

    metadata = json.loads(fetch(api_base, 500_000))
    branch = metadata.get("default_branch")
    if not branch:
        raise ValueError("GitHub repository did not declare a default branch")
    tree_url = api_base + "/git/trees/" + urllib.parse.quote(branch, safe="") + "?recursive=1"
    tree = json.loads(fetch(tree_url, 12_000_000))
    nodes = tree.get("tree", [])
    skill_paths = sorted(node["path"] for node in nodes if node.get("type") == "blob" and node.get("path", "").endswith("SKILL.md"))
    if len(skill_paths) > 5000:
        raise ValueError("Repository skill tree is too large for safe catalog inspection")
    query_terms = _tokens(query)
    cap = max(1, min(int(max_candidates), 20))
    preliminary = sorted(skill_paths, key=lambda path: (-len(query_terms & _tokens(path.replace("/", " ").replace("-", " "))), path))
    # Probe a small bounded set of descriptions before choosing finalists; path
    # names alone miss useful skills and can bias broad repositories.
    probe_cap = min(32, max(cap, min(20, cap * 4)))
    probed = []
    for skill_path in preliminary[:probe_cap]:
        raw_url = f"https://raw.githubusercontent.com/{owner}/{repository}/{urllib.parse.quote(branch, safe='/')}/{urllib.parse.quote(skill_path, safe='/')}"
        content = fetch(raw_url, 200_000).decode("utf-8", "replace")
        meta = _frontmatter(content)
        description = meta.get("description", "")
        path_terms = _tokens(skill_path.replace("/", " ").replace("-", " "))
        description_terms = _tokens(description)
        path_matches = len(query_terms & path_terms)
        description_matches = len(query_terms & description_terms)
        probed.append({"path": skill_path, "content": content, "meta": meta,
                       "relevance": round(path_matches * 2 + description_matches, 3),
                       "path_matches": path_matches, "description_matches": description_matches})
    probed.sort(key=lambda row: (-row["relevance"], row["path"]))
    candidates = []
    for probe in probed[:cap]:
        skill_path = probe["path"]
        content = probe["content"]
        meta = probe["meta"]
        prefix = skill_path.rsplit("/", 1)[0]
        resources = [node["path"] for node in nodes if node.get("type") == "blob" and node.get("path", "").startswith(prefix + "/") and node["path"] != skill_path]
        script_paths = [path for path in resources if re.search(r"(^|/)(scripts?|bin)/|\.(py|ps1|sh|js|mjs)$", path, re.I)][:10]
        reference_paths = {path for path in resources if re.search(r"(^|/)(references?|docs?)/", path, re.I)}
        resource_set = set(resources)
        for linked in re.findall(r"\[[^\]]*\]\(([^)]+)\)", content):
            target = urllib.parse.unquote(linked.strip().split("#", 1)[0].split("?", 1)[0].strip("<>"))
            if not target or target.startswith(("https://", "http://", "mailto:", "/")):
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(skill_path), target))
            if resolved in resource_set:
                reference_paths.add(resolved)
        license_path = next((path for path in resources if Path(path).name.casefold() in {"license", "license.txt", "license.md"}), None)
        script_findings = []
        for script in script_paths[:3]:
            script_url = f"https://raw.githubusercontent.com/{owner}/{repository}/{urllib.parse.quote(branch, safe='/')}/{urllib.parse.quote(script, safe='/')}"
            script_text = fetch(script_url, 32_000).decode("utf-8", "replace")
            patterns = [pattern for pattern in (r"\bsubprocess\b", r"\bos\.remove\b", r"\brm\s+-rf\b", r"\bInvoke-Expression\b", r"\bcurl\b", r"\bwget\b", r"https?://") if re.search(pattern, script_text, re.I)]
            script_findings.append({"path":script, "chars_reviewed":len(script_text), "risk_patterns":patterns, "executed":False})
        license_url = (f"https://raw.githubusercontent.com/{owner}/{repository}/{urllib.parse.quote(branch, safe='/')}/{urllib.parse.quote(license_path, safe='/')}" if license_path else None)
        license_text = fetch(license_url, 64_000).decode("utf-8", "replace") if license_url else None
        body = content.split("---", 2)[-1] if meta else content
        candidates.append({"skill_id":meta.get("name", Path(prefix).name), "description":meta.get("description", ""),
            "path":skill_path, "source_repository":metadata.get("full_name", f"{owner}/{repository}"),
            "source_url":repo_url, "default_branch":branch, "tree_sha":tree.get("sha"),
            "query_relevance_score":probe["relevance"], "path_term_matches":probe["path_matches"],
            "description_term_matches":probe["description_matches"],
            "repository_pushed_at":metadata.get("pushed_at"), "license_spdx":(metadata.get("license") or {}).get("spdx_id"),
            "declared_skill_license":meta.get("license"), "skill_license_path":license_path,
            "skill_license_content_hash":hashlib.sha256(license_text.encode()).hexdigest() if license_text else None,
            "compatibility":meta.get("compatibility"), "version":meta.get("version"),
            "revision_sha256":hashlib.sha256(content.encode()).hexdigest(), "instruction_chars":len(content),
            "estimated_tokens_utf8_div4_not_actual":math.ceil(len(content.encode("utf-8"))/4),
            "references":sorted(reference_paths)[:20], "scripts":script_paths, "script_review":script_findings,
            "dependency_hints":sorted(set(re.findall(r"(?i)\b(?:pip install|npm install|uv add|requires? [A-Za-z0-9_.-]+)", body))),
            "review_flags":{"missing_metadata":not bool(meta.get("name") and meta.get("description")),
                "license_needs_confirmation":not bool(meta.get("license") or (metadata.get("license") or {}).get("spdx_id")),
                "has_executable_resources":bool(script_paths), "reviewed_content_was_executed":False},
            "review_status":"CANDIDATE_REQUIRES_HUMAN_DECISION"})
    result = {"status":"DISCOVERED" if candidates else "NO_MATCHING_SKILLS", "source":repo_url,
        "source_verified_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "repository_license_spdx":(metadata.get("license") or {}).get("spdx_id"),
        "repository_pushed_at":metadata.get("pushed_at"), "tree_sha":tree.get("sha"),
        "query":query, "limit":cap, "candidates_reviewed":len(candidates),
        "install_performed":False, "scripts_executed":False, "candidates":candidates}
    if project_root:
        dest=project_root/".fiola"/"cache"/"external-skills";dest.mkdir(parents=True,exist_ok=True)
        safe_repo=re.sub(r"[^a-zA-Z0-9_.-]","_",f"{owner}-{repository}")
        (dest/f"{safe_repo}.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return result

