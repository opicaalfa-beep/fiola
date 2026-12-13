"""Evidence-first checks for managed agent outputs; no model self-rating as proof."""
from __future__ import annotations

import re
from typing import Any


def assess_execution(result: dict[str, Any]) -> dict[str, Any]:
    execution = result.get("execution_log", {})
    events = result.get("provider_events", [])
    commands = [event for event in events if event.get("type") == "command_execution"]
    test_runner = re.compile(r"(?:\bpython(?:\.exe)?\s+(?:-m\s+)?(?:pytest|unittest)\b|\bpytest(?:\.exe)?\b|\bunittest\b|\bjest\b|\bvitest\b|\bplaywright\s+test\b|\bcargo\s+test\b|\bgo\s+test\b|\bdotnet\s+test\b|\bmvn\s+test\b|\bgradle\s+test\b|\bmake\s+test\b|\b(?:npm|pnpm)\s+(?:run\s+)?test(?:[:\s]|$)|\byarn\s+test\b)", re.I)
    test_commands = [event for event in commands if test_runner.search(event.get("command", ""))]
    successful_commands = [event for event in commands if event.get("exit_code") == 0]
    read_commands = [event for event in successful_commands if re.search(r"\b(Get-Content|type|cat|head|sed|rg|grep|Select-String)\b", event.get("command", ""), re.I)]
    claims_tests = bool(re.search(r"\b(tests? (?:passed|succeeded|are green)|all tests pass)\b", result.get("output", ""), re.I))
    if result.get("status") in {"failed", "blocked", "timeout", "cancelled"}:
        run_status = "NOT_COMPLETED"
    elif execution.get("exit_code") == 0 and result.get("output", "").strip():
        run_status = "PROCESS_AND_OUTPUT_VERIFIED"
    else:
        run_status = "INCOMPLETE_EVIDENCE"
    test_status = "PASS" if any(event.get("exit_code") == 0 for event in test_commands) else "NOT_OBSERVED"
    if claims_tests and test_status != "PASS":
        test_status = "CLAIM_UNVERIFIED"
    context_gap = bool(re.search(r"insufficient context|not enough context|could not find (?:the )?(?:file|module|information)|need to inspect (?:more|additional)|missing required context", result.get("output", ""), re.I))
    next_action = ("diagnose_runtime" if run_status != "PROCESS_AND_OUTPUT_VERIFIED" else
                   "run_tests_under_provider_policy" if test_status == "CLAIM_UNVERIFIED" else
                   "expand_context_and_retry_if_task_remains_blocked" if context_gap else
                   "independently_review_artifacts_and_checks")
    return {"status": "PARTIAL" if run_status == "PROCESS_AND_OUTPUT_VERIFIED" else "NOT_VERIFIED",
            "process_and_output": run_status,
            "successful_tool_commands_observed": len(successful_commands),
            "test_commands_observed": len(test_commands), "tests": test_status,
            "successful_read_commands_observed": len(read_commands),
            "source_reads": "READ_COMMANDS_OBSERVED_CONTENT_NOT_INDEPENDENTLY_VERIFIABLE" if read_commands else "NOT_OBSERVED",
            "functional_correctness": "NOT_AUTOMATICALLY_VERIFIED",
            "context_gap_detected": context_gap, "recommended_next_action": next_action,
            "quality_dimensions": {"accuracy": "not measured", "functional_correctness": "not measured",
                "code_quality": "not measured", "architecture_quality": "not measured", "design_quality": "not applicable or not measured",
                "maintainability": "not measured", "test_coverage": "not measured", "security": "not measured",
                "requirements_completeness": "not measured", "token_cost": execution.get("token_usage", {}).get("actual_provider_tokens") or "provider usage not reported"}}

