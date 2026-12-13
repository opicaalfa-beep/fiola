"""Retrieval-assisted design knowledge, evidence handling and practice challenges.

This module does not train model weights. It supplies compact, sourced knowledge,
records practice and keeps subjective evaluations separate from automated checks.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DATA_ROOT = Path(__file__).resolve().parent / "data" / "design"
STYLE_NAMES = {
    "minimalism", "modern_saas", "corporate", "editorial", "brutalism", "neo_brutalism",
    "glassmorphism", "neumorphism", "swiss_design", "material_inspired", "flat_design",
    "skeuomorphism", "luxury", "retro", "experimental", "illustration_led", "typography_led",
    "data_dense", "playful", "futuristic",
}
DESIGN_MARKERS = (
    "design", "ui", "ux", "interface", "layout", "visual", "responsive", "screen", "prototype",
    "dashboard", "brand", "creative", "accessibility", "style", "component", "wireframe", "landing page",
    "typography", "color palette", "design system", "screenshot", "rtl", "user flow",
)
EVALUATION_WEIGHTS = {
    "visual_quality": 20,
    "ux_quality": 15,
    "creativity_originality": 15,
    "layout_composition": 10,
    "typography_color": 10,
    "design_system_quality": 10,
    "consistency": 5,
    "responsive_quality": 5,
    "interaction_design": 5,
    "accessibility": 5,
}
PREFERENCE_CATEGORIES = {
    "typography", "colors", "layout", "composition", "density", "visual_style", "ux",
    "originality", "brand_identity", "other", "unspecified",
}
REFERENCE_RIGHTS = {"metadata_only", "open_license", "owned", "permission_granted", "unknown", "proprietary"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@lru_cache(maxsize=8)
def _load(name: str) -> dict[str, Any]:
    if name not in {"taxonomy", "visual_styles", "principles", "references", "curriculum", "benchmarks"}:
        raise ValueError("Unknown design knowledge file")
    path = DATA_ROOT / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _clone(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False))


def _normalize(value: str) -> str:
    return re.sub(r"[\s_-]+", " ", str(value).casefold()).strip()


def _phrase_match(text: str, phrase: str) -> bool:
    haystack, needle = _normalize(text), _normalize(phrase)
    if not needle:
        return False
    expression = re.escape(needle).replace(r"\ ", r"[\s_-]+")
    return re.search(rf"(?<!\w){expression}(?!\w)", haystack, re.UNICODE) is not None


def _matched_aliases(text: str, aliases: list[str]) -> list[str]:
    return [alias for alias in aliases if _phrase_match(text, alias)]


def _design_related(task: str) -> bool:
    return any(_phrase_match(task, marker) for marker in DESIGN_MARKERS)


def _ranked_matches(text: str, rows: list[dict[str, Any]], aliases_key: str = "aliases", limit: int = 5) -> list[dict[str, Any]]:
    found = []
    for row in rows:
        aliases = row.get(aliases_key, [])
        matches = _matched_aliases(text, aliases)
        if not matches and _phrase_match(text, row.get("name", row.get("id", "")).replace("_", " ")):
            matches = [row.get("name", row.get("id", ""))]
        if matches:
            found.append({"id": row.get("id"), "name": row.get("name", row.get("id")),
                          "evidence_terms": matches, "match_count": len(matches)})
    return sorted(found, key=lambda item: (-item["match_count"], str(item["id"])))[:limit]


def classify_design_request(task: str) -> dict[str, Any]:
    """Classify separate design axes from explicit language; absent axes stay unknown."""
    if not isinstance(task, str) or not task.strip():
        raise ValueError("A non-empty design request is required")
    taxonomy = _load("taxonomy")
    return {
        "design_related": _design_related(task),
        "axes": {
            "product_types": _ranked_matches(task, taxonomy["product_types"], limit=6),
            "interface_types": _ranked_matches(task, [*taxonomy["interface_types"], *taxonomy.get("additional_interface_types", [])], limit=6),
            "layouts": _ranked_matches(task, taxonomy["layouts"], aliases_key="aliases", limit=6),
            "navigation_patterns": _ranked_matches(task, taxonomy["navigation_patterns"], aliases_key="aliases", limit=6),
            "visual_styles": _ranked_matches(task, _load("visual_styles")["styles"], aliases_key="aliases", limit=6),
            "components": _ranked_matches(task, taxonomy["components"], limit=8),
        },
        "taxonomy_axes": _clone(taxonomy["taxonomy_axes"]),
        "confidence_policy": "keyword evidence only; no match means unknown, not negative evidence",
    }


def _topic_score(task: str, row: dict[str, Any]) -> int:
    haystack = " ".join([row.get("title", ""), row.get("id", ""), *row.get("tags", [])])
    return sum(1 for term in row.get("tags", []) if _phrase_match(task, term)) + sum(
        1 for token in re.findall(r"[\w-]+", _normalize(task), re.UNICODE) if len(token) > 3 and _phrase_match(haystack, token)
    )


def retrieve_design_knowledge(task: str, limit: int = 5, include_sources: bool = True) -> dict[str, Any]:
    """Return compact metadata and relevant authored principles, never reference images."""
    if not isinstance(task, str) or not task.strip():
        raise ValueError("A non-empty query is required")
    limit = max(1, min(int(limit), 12))
    principles = _load("principles")["knowledge_areas"]
    ranked = sorted((( _topic_score(task, row), row) for row in principles), key=lambda pair: (-pair[0], pair[1]["id"]))
    selected = [row for score, row in ranked if score > 0][:limit]
    if not selected and _design_related(task):
        preferred = ["user_research", "information_architecture", "interaction_design", "design_systems", "responsive_design", "accessibility"]
        by_id = {row["id"]: row for row in principles}
        selected = [by_id[key] for key in preferred[:min(4, limit)]]
    taxonomy = _load("taxonomy")
    matches = classify_design_request(task)
    product_types = {row["id"]: row for row in taxonomy["product_types"]}
    family_ids = {product_types[row["id"]]["family"] for row in matches["axes"]["product_types"]
                  if row["id"] in product_types and product_types[row["id"]].get("family")}
    families = [row for row in taxonomy["product_families"] if row["id"] in family_ids]
    style_ids = {row["id"] for row in matches["axes"]["visual_styles"]}
    style_rows = [row for row in _load("visual_styles")["styles"] if row["id"] in style_ids]
    source_ids = list(dict.fromkeys(source for row in selected for source in row.get("sources", [])))
    reference_sources = {row["id"]: row for row in _load("references")["sources"]}
    return {
        "classification": matches,
        "product_families": _clone(families),
        "explicit_visual_style_matches": _clone(style_rows),
        "knowledge": [{"id": row["id"], "title": row["title"], "principles": row["principles"],
                       "limits": row.get("limits", []), "source_ids": row.get("sources", [])} for row in selected],
        "sources": [{"id": reference_sources[key]["id"], "title": reference_sources[key]["title"],
                     "url": reference_sources[key]["url"], "source_type": reference_sources[key]["source_type"],
                     "verified_on": reference_sources[key]["verified_on"],
                     "review_status": reference_sources[key].get("review_status", "VERIFIED_METADATA_AND_SCOPE")}
                    for key in source_ids if key in reference_sources] if include_sources else [],
        "asset_policy": "No reference images are bundled. Describe only visible evidence; obtain rights before retaining assets.",
        "research_policy": "No user research was supplied unless explicitly present in the brief; label assumptions and validation questions.",
    }


def design_context_for_task(task: str) -> dict[str, Any] | None:
    """Context packet extension used by Fiola only for design-related tasks."""
    if not _design_related(task):
        return None
    knowledge = retrieve_design_knowledge(task, limit=5)
    # Keep prompts compact and avoid loading entire catalog entries.
    return {
        "classification": knowledge["classification"],
        "knowledge": knowledge["knowledge"],
        "reference_sources": knowledge["sources"],
        "decision_rules": [
            "Keep product type, interface type, navigation pattern, layout pattern and visual style as separate decisions.",
            "Do not choose a visual style solely from product type; use one only when the brief provides a reason.",
            "Mark facts, hypotheses, visible observations and untested assumptions separately.",
            "Make the planned design system drive the implemented tokens and components.",
            "Separate automated browser metrics from image-based visual critique and real user research.",
            "For Arabic/RTL, test mixed-direction text, numerals, controls and mirrored relationships; setting direction alone is insufficient.",
            "Do not copy a reference product's distinctive composition or brand assets.",
        ],
        "research_policy": knowledge["research_policy"],
        "asset_policy": knowledge["asset_policy"],
        "context_source": "Fiola Design Knowledge Registry",
    }


def build_creative_direction_brief(brief: str, alternatives: int = 1,
                                  reference_analysis: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a decision scaffold; leave user intent and style choices unfilled."""
    alternatives = max(1, min(int(alternatives), 3))
    knowledge = retrieve_design_knowledge(brief, limit=6)
    from .visual_library import library_root, search as search_visual_library
    library = library_root()
    visual_references = (search_visual_library(library, brief, category="visual_inspiration", limit=3)
                         if (library / "library.sqlite3").is_file() else [])
    axes = knowledge["classification"]["axes"]
    reference_synthesis = reference_analysis.get("synthesis", {}) if reference_analysis else {}
    reference_evidence = ({"review_id": reference_analysis.get("review_id"),
                           "status": reference_analysis.get("status"),
                           "images": [{"path": row.get("path"), "sha256": row.get("sha256"),
                                       "observations": next((finding.get("observations") for finding in reference_analysis.get("image_findings", [])
                                                             if finding.get("image_id") == row.get("id")), "")}
                                      for row in reference_analysis.get("images", [])],
                           "synthesis": reference_synthesis,
                           "provider_attestation": reference_analysis.get("provider_attestation", "NOT_AVAILABLE")}
                          if reference_analysis else None)
    return {
        "schema_version": 1,
        "status": "REFERENCE_GROUNDED_SCAFFOLD_REQUIRES_DESIGN_DECISIONS" if reference_analysis else "SCAFFOLD_REQUIRES_DESIGN_DECISIONS",
        "brief": brief.strip(),
        "product_understanding": {"product_types": axes["product_types"], "interface_types": axes["interface_types"]},
        "user_evidence": {"facts": [], "hypotheses": [], "research_not_supplied": True},
        "creative_direction": {
            "alternatives_requested": alternatives,
            "product_personality": None,
            "brand_positioning": None,
            "emotional_direction": None,
            "visual_style": None,
            "color_direction": None,
            "typography_direction": None,
            "layout_direction": axes["layouts"],
            "navigation_direction": axes["navigation_patterns"],
            "component_direction": [],
            "interaction_direction": [],
            "responsive_direction": [],
            "reference_color_evidence": [color for finding in (reference_analysis or {}).get("image_findings", []) for color in finding.get("palette", [])],
            "reference_constraints": [value for value in (reference_synthesis.get("shared_direction"),
                                                            reference_synthesis.get("project_adaptation"),
                                                            reference_synthesis.get("originality_guard")) if value],
            "color_priority": reference_synthesis.get("color_priority") if reference_analysis else None,
            "overall_direction_priority": reference_synthesis.get("overall_direction_priority") if reference_analysis else None,
            "rationale_required": True,
        },
        "reference_analysis": reference_evidence,
        "reference_principles": knowledge["knowledge"],
        "rights_verified_visual_references": visual_references,
        "visual_reference_policy": "Reference library images are never attached or transmitted automatically; this command uses saved host-reported user reference analysis and does not reopen or retransmit source image bytes.",
        "rights_and_originality": "Use references to extract principles; do not copy protected product identities or assets.",
    }


def design_evaluation_rubric() -> dict[str, Any]:
    return {"scale": "0–5 with anchored rationale supplied by evaluator", "weights": _clone(EVALUATION_WEIGHTS),
            "score_policy": "An overall score is returned only when every dimension has a score, explanation and evidence. Missing evidence is NOT_ASSESSED, never zero or an inferred score."}


def validate_design_evaluation(evaluation: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(evaluation, dict):
        raise ValueError("Evaluation must be a JSON object")
    evaluator = str(evaluation.get("evaluator", "")).strip()
    method = str(evaluation.get("method", "")).strip()
    if not evaluator or method not in {"automated", "vision_model", "independent_critique", "usability_test", "human"}:
        raise ValueError("Evaluation requires evaluator and a supported method")
    rows = evaluation.get("scores", [])
    if not isinstance(rows, list):
        raise ValueError("scores must be a list")
    accepted: dict[str, dict[str, Any]] = {}
    rejected: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            rejected.append({"reason": "score row is not an object"}); continue
        dimension = str(row.get("dimension", ""))
        score = row.get("score")
        evidence = row.get("evidence", [])
        explanation = str(row.get("explanation", "")).strip()
        if dimension not in EVALUATION_WEIGHTS:
            rejected.append({"dimension": dimension, "reason": "unknown dimension"}); continue
        if dimension in accepted:
            rejected.append({"dimension": dimension, "reason": "duplicate dimension"}); continue
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 5:
            rejected.append({"dimension": dimension, "reason": "score must be between 0 and 5"}); continue
        if not isinstance(evidence, list) or not evidence or not all(isinstance(item, str) and item.strip() for item in evidence):
            rejected.append({"dimension": dimension, "reason": "score requires at least one evidence reference"}); continue
        if not explanation:
            rejected.append({"dimension": dimension, "reason": "score requires an explanation"}); continue
        accepted[dimension] = {"score": float(score), "evidence": evidence[:20], "explanation": explanation[:1200],
                               "method": method, "evaluator": evaluator}
    missing = [dimension for dimension in EVALUATION_WEIGHTS if dimension not in accepted]
    overall = None
    if not missing and not rejected:
        overall = round(sum(accepted[key]["score"] * weight for key, weight in EVALUATION_WEIGHTS.items()) / 100, 2)
    return {"status": "VERIFIED_COMPLETE" if overall is not None else "PARTIAL",
            "overall_score_0_to_5": overall, "dimensions": accepted,
            "not_assessed": missing, "rejected_rows": rejected,
            "weights": _clone(EVALUATION_WEIGHTS), "method": method, "evaluator": evaluator,
            "note": "A weighted score is a summary of the submitted evidence, not proof of professional quality or conformance."}


def list_exercises(category: str | None = None) -> list[dict[str, Any]]:
    exercises = _load("curriculum")["exercises"]
    rows = exercises if category is None else [row for row in exercises if row["type"] == category or row["module"] == category]
    return _clone(rows)


def list_curriculum() -> dict[str, Any]:
    data = _load("curriculum")
    return {"program": data["program"], "training_type": data["training_type"], "modules": _clone(data["modules"]),
            "exercise_count": len(data["exercises"]), "exercise_types": data["exercise_types"],
            "evaluation_policy": data["evaluation_policy"]}


def _attempt_path(root: Path, attempt_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", attempt_id):
        raise ValueError("Invalid Design Gym attempt ID")
    base = (root / ".fiola" / "design-gym" / "attempts").resolve()
    path = (base / attempt_id).resolve()
    try: path.relative_to(base)
    except ValueError as exc: raise ValueError("Attempt path escapes Design Gym") from exc
    return path


def start_exercise(root: Path, exercise_id: str) -> dict[str, Any]:
    exercise = next((row for row in _load("curriculum")["exercises"] if row["id"] == exercise_id), None)
    if exercise is None:
        raise ValueError(f"Unknown design exercise: {exercise_id}")
    attempt_id = uuid.uuid4().hex
    path = _attempt_path(root.resolve(), attempt_id)
    workspace = path / "workspace"
    workspace.mkdir(parents=True, exist_ok=False)
    now = _utc_now()
    state = {"attempt_id": attempt_id, "exercise_id": exercise_id, "status": "READY", "started_at": now,
             "workspace": str(workspace), "training_type": "practice_not_weight_training", "result": None,
             "lesson_promotion": "NOT_AUTOMATIC"}
    (path / "exercise.json").write_text(json.dumps(exercise, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (path / "state.json").write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (workspace / "DESIGN_BRIEF.md").write_text(f"# {exercise['id']}\n\n{exercise['brief']}\n", encoding="utf-8")
    return {**state, "exercise": _clone(exercise), "attempt_directory": str(path),
            "brief_path": str(workspace / "DESIGN_BRIEF.md")}


def record_exercise_result(root: Path, attempt_id: str, run: dict[str, Any]) -> dict[str, Any]:
    path = _attempt_path(root.resolve(), attempt_id)
    state_path = path / "state.json"
    if not state_path.is_file(): raise ValueError("Design Gym attempt was not found")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state["status"] not in {"READY", "RUNNING"}: raise ValueError("Design Gym attempt is not runnable")
    state["status"] = "SUBMITTED" if run.get("status") == "completed" else str(run.get("status", "FAILED")).upper()
    state["completed_at"] = _utc_now()
    state["orchestration"] = {key: run.get(key) for key in ("id", "status", "report") if run.get(key) is not None}
    results = run.get("results", [])
    state["agent_results"] = [{"agent": item.get("agent"), "status": item.get("status"),
                               "attempts": item.get("attempts"), "token_usage": item.get("token_usage"),
                               "execution_log": item.get("execution_log")} for item in results]
    outputs = [str(item.get("output", "")) for item in results if item.get("output")]
    if outputs:
        state["submission_path"] = str(path / "submission.md")
        (path / "submission.md").write_text("\n\n---\n\n".join(outputs), encoding="utf-8")
    state["evaluation_status"] = "NOT_ASSESSED"
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return state


def record_exercise_evaluation(root: Path, attempt_id: str, assessment: dict[str, Any]) -> dict[str, Any]:
    path = _attempt_path(root.resolve(), attempt_id)
    state_path = path / "state.json"
    if not state_path.is_file(): raise ValueError("Design Gym attempt was not found")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state["status"] != "SUBMITTED": raise ValueError("Only a completed submission can be evaluated")
    exercise = json.loads((path / "exercise.json").read_text(encoding="utf-8"))
    expected = set(exercise["rubric"])
    if not isinstance(assessment, dict) or not assessment.get("evaluator") or assessment.get("method") not in {"human", "independent_critique", "automated", "vision_model"}:
        raise ValueError("Assessment requires evaluator and method")
    rows = assessment.get("criteria", [])
    accepted: dict[str, Any] = {}; rejected = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict): rejected.append("criterion row is invalid"); continue
        criterion = str(row.get("criterion", "")); score = row.get("score"); evidence = row.get("evidence")
        if criterion not in expected: rejected.append(f"unexpected criterion: {criterion}"); continue
        if criterion in accepted: rejected.append(f"duplicate criterion: {criterion}"); continue
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 5: rejected.append(f"invalid score: {criterion}"); continue
        if not isinstance(evidence, list) or not evidence or not all(isinstance(item, str) and item.strip() for item in evidence): rejected.append(f"missing evidence: {criterion}"); continue
        accepted[criterion] = {"score": float(score), "evidence": evidence[:20], "note": str(row.get("note", ""))[:1000]}
    missing = sorted(expected - set(accepted))
    complete = not missing and not rejected
    evaluation = {"status": "ASSESSED" if complete else "PARTIAL", "evaluator": str(assessment["evaluator"])[:120],
                  "method": assessment["method"], "criteria": accepted, "not_assessed": missing,
                  "rejected": rejected, "mean_score_0_to_5": round(sum(row["score"] for row in accepted.values()) / len(accepted), 2) if complete else None,
                  "lesson_promotion": "NOT_AUTOMATIC"}
    (path / "evaluation.json").write_text(json.dumps(evaluation, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    state["evaluation_status"] = evaluation["status"]
    state["evaluated_at"] = _utc_now()
    state["evaluation_path"] = str(path / "evaluation.json")
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return evaluation


def design_gym_progress(root: Path) -> dict[str, Any]:
    attempts_root = root / ".fiola" / "design-gym" / "attempts"
    attempts = []
    if attempts_root.is_dir():
        for path in attempts_root.iterdir():
            state_path = path / "state.json"
            if state_path.is_file():
                try: attempts.append(json.loads(state_path.read_text(encoding="utf-8")))
                except (OSError, json.JSONDecodeError): continue
    assessed = [item for item in attempts if item.get("evaluation_status") == "ASSESSED"]
    return {"attempt_count": len(attempts), "submitted_count": sum(item.get("status") == "SUBMITTED" for item in attempts),
            "assessed_count": len(assessed), "unassessed_count": sum(item.get("status") == "SUBMITTED" and item.get("evaluation_status") != "ASSESSED" for item in attempts),
            "practice_not_weight_training": True, "verified_lessons_promoted": 0,
            "attempts": [{key: item.get(key) for key in ("attempt_id", "exercise_id", "status", "started_at", "completed_at", "evaluation_status")} for item in attempts]}


def add_design_preference(root: Path, category: str, statement: str, reason: str | None = None) -> dict[str, Any]:
    category = str(category).casefold().strip()
    if category not in PREFERENCE_CATEGORIES: raise ValueError("Unknown design preference category")
    statement = str(statement).strip()
    if not statement or len(statement) > 1000: raise ValueError("Preference statement must be 1–1000 characters")
    from .memory import scrub
    row = {"id": uuid.uuid4().hex, "record_type": "user_design_preference", "category": category,
           "statement": scrub(statement), "reason": scrub(str(reason).strip()) if reason and str(reason).strip() else "unspecified",
           "source": "explicit_user_entry", "scope": "project", "created_at": _utc_now(),
           "generalization": "never_automatic"}
    path = root / ".fiola" / "design-knowledge" / "preferences.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream: stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"status": "stored_as_user_preference", "category": category, "reason": row["reason"], "scope": "project", "id": row["id"]}


def list_reference_sources() -> dict[str, Any]:
    return _clone(_load("references"))


def design_catalog_summary() -> dict[str, Any]:
    taxonomy = _load("taxonomy")
    curriculum = _load("curriculum")
    return {"taxonomy_axes": taxonomy["taxonomy_axes"],
            "product_families": len(taxonomy["product_families"]), "product_types": len(taxonomy["product_types"]),
            "interface_types": len(taxonomy["interface_types"]) + len(taxonomy.get("additional_interface_types", [])),
            "layouts": len(taxonomy["layouts"]), "navigation_patterns": len(taxonomy["navigation_patterns"]),
            "components": len(taxonomy["components"]), "visual_styles": len(_load("visual_styles")["styles"]),
            "knowledge_areas": len(_load("principles")["knowledge_areas"]),
            "modules": len(curriculum["modules"]), "exercises": len(curriculum["exercises"]),
            "reference_sources": len(_load("references")["sources"]), "image_assets_bundled": 0,
            "training_type": curriculum["training_type"]}


def run_design_taxonomy_benchmark() -> dict[str, Any]:
    """Run held-out lexical examples across taxonomy axes; this is not a creative quality benchmark."""
    cases = _load("benchmarks")["cases"]
    axes = ("product_types", "interface_types", "layouts", "navigation_patterns", "visual_styles", "components")
    details = []; totals = {axis: {"tp": 0, "fp": 0, "fn": 0} for axis in axes}
    for case in cases:
        classified = classify_design_request(case["brief"])["axes"]
        actual = {axis: {item["id"] for item in classified[axis]} for axis in axes}
        expected = {axis: set(case.get(f"expected_{axis}", [])) for axis in axes}
        axis_results = {}
        for axis in axes:
            tp = len(actual[axis] & expected[axis]); fp = len(actual[axis] - expected[axis]); fn = len(expected[axis] - actual[axis])
            for key, value in (("tp", tp), ("fp", fp), ("fn", fn)): totals[axis][key] += value
            axis_results[axis] = {"expected": sorted(expected[axis]), "actual": sorted(actual[axis]), "true_positive": tp, "false_positive": fp, "false_negative": fn}
        details.append({"case_id": case["id"], "axes": axis_results})
    metrics = {}
    for axis, row in totals.items():
        precision = row["tp"] / max(1, row["tp"] + row["fp"])
        recall = row["tp"] / max(1, row["tp"] + row["fn"])
        metrics[axis] = {**row, "precision": round(precision, 3), "recall": round(recall, 3),
                         "f1": round(2 * precision * recall / max(0.000001, precision + recall), 3)}
    return {"status": "COMPLETED", "dataset_id": _load("benchmarks")["dataset_id"],
            "case_count": len(cases), "metrics": metrics, "cases": details,
            "scope": "Held-out prompt wording across six taxonomy axes; deterministic keyword matching only. It does not assess visual analysis, UX judgment, creativity or user outcomes."}


def submit_exercise_text(root: Path, attempt_id: str, text: str, source: str = "user") -> dict[str, Any]:
    path = _attempt_path(root.resolve(), attempt_id)
    state_path = path / "state.json"
    if not state_path.is_file(): raise ValueError("Design Gym attempt was not found")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state["status"] != "READY": raise ValueError("Design Gym attempt is not accepting a submission")
    if not isinstance(text, str) or not text.strip() or len(text) > 250_000: raise ValueError("Submission must be 1–250000 characters")
    if source not in {"user", "agent"}: raise ValueError("Submission source must be user or agent")
    from .memory import scrub
    content = scrub(text)
    submission_path = path / "submission.md"
    submission_path.write_text(content, encoding="utf-8")
    state.update({"status": "SUBMITTED", "completed_at": _utc_now(), "submission_path": str(submission_path),
                  "submission_source": source, "submission_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                  "evaluation_status": "NOT_ASSESSED", "lesson_promotion": "NOT_AUTOMATIC"})
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return state


def register_design_reference(root: Path, metadata: dict[str, Any]) -> dict[str, Any]:
    """Store descriptive metadata; a local image is accepted only with an explicit rights basis."""
    required = {"product_type", "interface_type", "platform", "layout_pattern", "navigation_pattern", "visual_style",
                "typography_characteristics", "color_characteristics", "main_components", "ux_patterns", "visual_hierarchy",
                "strengths", "weaknesses", "lessons", "source_url", "source_organization", "rights_status", "capture_date", "verified_date"}
    missing = sorted(required - set(metadata))
    if missing: raise ValueError("Missing reference metadata: " + ", ".join(missing))
    parsed = urlparse(str(metadata["source_url"]))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname: raise ValueError("Reference URL must be http or https")
    rights = str(metadata["rights_status"])
    if rights not in REFERENCE_RIGHTS: raise ValueError("Unknown rights status")
    row = {key: metadata[key] for key in required}
    for key, value in row.items():
        if isinstance(value, str) and len(value) > 2000: raise ValueError(f"Reference field too long: {key}")
    for key in ("main_components", "ux_patterns", "visual_hierarchy", "strengths", "weaknesses", "lessons"):
        if not isinstance(row[key], list): raise ValueError(f"{key} must be a list")
    asset_path = metadata.get("asset_path")
    if asset_path:
        if rights not in {"open_license", "owned", "permission_granted"}:
            raise ValueError("Retaining an image requires open-license, owned or permission-granted rights")
        raw = Path(str(asset_path))
        asset = raw.resolve() if raw.is_absolute() else (root / raw).resolve()
        allowed = (root / ".fiola" / "design-references").resolve()
        try: asset.relative_to(allowed)
        except ValueError as exc: raise ValueError("Reference asset must already be inside .fiola/design-references") from exc
        if not asset.is_file() or asset.stat().st_size > 20 * 1024 * 1024: raise ValueError("Reference asset is missing or exceeds 20 MiB")
        row["asset"] = {"path": str(asset.relative_to(root)).replace("\\", "/"), "sha256": hashlib.sha256(asset.read_bytes()).hexdigest(),
                        "size_bytes": asset.stat().st_size, "rights_status": rights}
    row.update({"reference_id": uuid.uuid4().hex, "registered_at": _utc_now(), "asset_retained": bool(asset_path)})
    destination = root / ".fiola" / "design-knowledge" / "references.jsonl"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("a", encoding="utf-8") as stream: stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"status": "registered", "reference_id": row["reference_id"], "asset_retained": row["asset_retained"], "rights_status": rights}


def build_visual_critic_task(report_path: Path, screenshots: list[Path], metrics: list[dict[str, Any]], baseline: bool) -> str:
    return ("You are the independent visual critic for this design. Inspect the images actually attached to this Codex request; do not infer appearance from filenames or CSS. "
            "If an image cannot be viewed, explicitly return BLOCKED with no visual findings. Do not claim user testing or accessibility conformance. "
            "Return JSON with status PASS or BLOCKED, image_observations (each includes screenshot path/id and viewport), and findings. "
            "Each finding must include issue, visible evidence, user impact, severity (low/medium/high/critical), recommendation and a concrete recheck. "
            "Separate visible image observations from automated browser metrics and inferred interactions. Review hierarchy, typography, color roles, spacing, alignment, density, responsiveness, consistency and visible interaction states. "
            f"A baseline comparison {'is' if baseline else 'is not'} included.\n\nREPORT: {report_path}\nSCREENSHOTS:\n" +
            "\n".join(str(path) for path in screenshots) + "\n\nAUTOMATED METRICS (not visual judgments):\n" +
            json.dumps(metrics, ensure_ascii=False))


def validate_visual_critic_output(output: str, expected_images: int) -> dict[str, Any]:
    """Require structured, image-specific observations before recording a review as completed."""
    text = str(output).strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    try:
        data = json.loads(text.strip())
    except json.JSONDecodeError:
        return {"valid": False, "reason": "Provider response is not the required JSON critique."}
    if not isinstance(data, dict):
        return {"valid": False, "reason": "Provider response must be a JSON object."}
    observations = data.get("image_observations")
    if data.get("status") != "PASS" or not isinstance(observations, list) or len(observations) < expected_images:
        return {"valid": False, "reason": "Provider did not return PASS with one image-specific observation per screenshot."}
    for row in observations:
        if not isinstance(row, dict) or not (any(str(row.get(key, "")).strip() for key in ("screenshot_path", "screenshot_id", "screenshot")) and str(row.get("viewport", "")).strip()):
            return {"valid": False, "reason": "An image observation lacks a screenshot reference and viewport."}
        visible = row.get("visible_observations", row.get("visible_observation",
                            row.get("observations", row.get("observation", row.get("visible_details")))))
        if not visible or isinstance(visible, list) and not any(str(item).strip() for item in visible):
            return {"valid": False, "reason": "An image observation lacks concrete visible details."}
    findings = data.get("findings")
    if not isinstance(findings, list):
        return {"valid": False, "reason": "Provider did not separate structured visual findings."}
    return {"valid": True, "image_observations": observations, "findings": findings,
            "status": data["status"], "note": "Structured response passed; a human still needs to confirm findings against pixels."}

