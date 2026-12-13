# Fiola Long-Running Execution

**Date:** 2026-12-13  
**Fiola:** 2.1.2  
**Result:** Durable task execution implemented and verified by the full local suite and live Codex CLI fixture tasks. Codex Desktop UI discovery was not exercised in this run. A multi-hour uninterrupted task was not run. The live redesign fixture reached all stages, but its screenshot URL served the pre-redesign page during Visual QA; that image result is not accepted as verification of the final design.

## Original timeout diagnosis

Codex Desktop recorded `team_run` ending after **300,009 ms** even though Fiola was given an internal agent timeout of **1,800 seconds**. A subsequent synchronous `workflow_status` call ended after **300,014 ms**. The call returned no Fiola result, process exit code, or runtime error. The evidence is in `.fiola/runs/long-running-execution-20261213-001/codex-timeout-observation.json`.

The call path explains the failure mode: `fiola/mcp_server.py` dispatches `call_tool()` inline from its stdio request loop. `team_run` invokes scoped/team orchestration synchronously, and `fiola/orchestration/runtime.py` waits for the agent subprocess. While that call is active, the same MCP request loop cannot service a second tool request. The MCP client cutoff can therefore expire before Fiola's larger internal agent deadline, and a follow-up call can wait behind the first.

This is classified as a **Codex Desktop/MCP call timeout**. It is **not evidence of Fiola's 1,800-second internal timeout**, and it does **not prove a Codex or Fiola runtime failure**. The real RSHQ project configuration was not opened. In the Fiola repo and current user Codex config, no explicit `tool_timeout_sec` was set for Fiola. Fiola's integration generator writes `tool_timeout_sec = 1900` for newly generated project-scoped config; that is not the effective timeout of the RSHQ workspace. The current Codex configuration reference documents a 60-second default for `mcp_servers.<id>.tool_timeout_sec` ([official configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)). The observed 300-second cutoff does not match the checked files, so the effective RSHQ override remains **unknown**. No timeout or Codex configuration was changed. See `.fiola/runs/long-running-execution-20261213-001/tool-timeout-config-check.json`.

## What changed

Fiola now starts a detached, independent worker from `long_task_start`, returns a persistent task ID promptly, and stores state under the selected project's `.fiola/long-tasks/` directory.

The task lifecycle uses SQLite with WAL and full synchronous commits for task/stage state, worker identity, heartbeat, cancellation request, and result metadata. Each task also has an append-only `events.jsonl`, a `worker.log`, and per-stage JSON artifacts. The worker has its own process group/session, so the MCP server connection can close while work continues. A fresh MCP connection can read status, progress, partial outputs, and final outputs using the same ID.

The complete managed stage sequence is:

`Analysis → Planning → Research → Design → Implementation → Testing → Visual QA → Final Verification`

Only the implementation stage can write, and writing is opt-in. Restricted writes require an explicit scope and file allowlist. Implementation runs in an isolated workspace. Final promotion verifies source hashes and allowlisted paths, backs up originals, and records a recoverable promotion journal. If an implementation attempt is interrupted, Fiola preserves that workspace under `artifacts/partial/`, restores the durable pre-write checkpoint, and retries from the clean checkpoint. Completed stages are not repeated. Partial stage output remains available from `long_task_result`.

Cancellation is cooperative. Fiola records the managed worker and agent process identities; it refuses a duplicate resume while those processes are alive. If a worker disappears, the task becomes interrupted. On Windows, terminating an orphan process tree requires a matching saved process creation identity so Fiola does not signal a recycled PID.

The implementation adds no training or continuous-learning behavior and does not change the Fiola version. `pyproject.toml` remains **2.1.2**.

## MCP tools

The six tools are registered in `fiola/mcp_server.py`:

| Tool | Purpose |
| --- | --- |
| `long_task_start` | Create durable task state, dispatch the background worker, and return the task ID. |
| `long_task_status` | Read overall status, active stage, stage outcomes, heartbeat, and managed process IDs. |
| `long_task_progress` | Read ordered progress events; pass the last `next_after_seq` after reconnecting. |
| `long_task_result` | Read completed and partial stage output, errors, artifact directory, and preserved incomplete implementation attempts. |
| `long_task_resume` | Resume an interrupted, failed, or cancelled task from the first incomplete stage, subject to process-liveness checks. |
| `long_task_cancel` | Request cancellation and preserve completed/partial output. |

The MCP server instructions now direct Codex to use `long_task_start` for long work, poll status/progress, retrieve results, and resume with the same task ID after reconnecting. Synchronous `team_run` remains for short work.

From Codex Desktop, the intended sequence is:

1. Call `long_task_start` once with the complete project request, mode, provider, per-stage timeout, and (only if authorized) explicit write scope and paths.
2. Save the returned `task_id` in the conversation.
3. Call `long_task_status` and `long_task_progress` as needed. After reconnecting, continue from the last event sequence using the same task ID.
4. Call `long_task_result` for partial or final outputs. Call `long_task_resume` only when status says it is safe, or `long_task_cancel` to stop it.

No new prompt is needed for each pipeline phase. In this active Codex conversation, the connected `mcp__fiola` tool catalog still lists the pre-change tools and does not expose `long_task_*`. The patched source was exercised through Fiola's actual stdio JSON-RPC server and Codex CLI, but Codex Desktop has not yet reloaded that MCP process/catalog. Restart or reconnect the Fiola MCP server (then start a fresh session if needed) before using these new tools. The Desktop UI was not automated or re-opened to verify the refreshed list.

## Verification results

| Check | Result | Evidence |
| --- | --- | --- |
| Existing suite baseline | **PASS — 109/109** | `baseline-unittest.txt`, `baseline-unittest.json` |
| Short, multi-stage worker task | **PASS** | `tests/test_long_tasks.py::test_short_multistage_worker_and_structured_artifacts` |
| Start returns independently of a task longer than 60 seconds | **PASS — 61.5+ seconds** | `tests/test_long_tasks.py::test_task_runs_beyond_sixty_seconds_without_blocking_start_call` |
| MCP disconnect during execution and retrieval from a new server connection | **PASS** | `tests/test_long_tasks.py::test_mcp_disconnect_and_new_connection_retrieves_running_then_final_result` |
| Cancel and resume; completed stages remain completed | **PASS** | `test_cancel_preserves_partial_stage_and_resume_does_not_repeat_completed_stages` |
| Failed stage resume; prior stage artifacts remain available | **PASS** | `test_failed_stage_resume_keeps_prior_results_and_does_not_repeat_them` |
| Worker crash and resume from durable stage checkpoint | **PASS** | `test_dead_worker_is_detected_and_resumed_from_durable_checkpoint` |
| Cancel verified orphan process tree after worker crash | **PASS** | `test_cancel_terminates_verified_orphan_agent_after_worker_crash` |
| Interrupted writer archive, clean checkpoint restore, partial artifact retrieval | **PASS** | `test_incomplete_implementation_is_archived_and_retrievable_before_clean_retry` |
| Promotion allowlist, conflict checks, repeat safety, crash recovery | **PASS** | Three `test_final_promotion_*` tests in `tests/test_long_tasks.py` |
| Real registered Codex agents on isolated read-only fixture | **PASS with gaps** | Task `ft-cf1dd5b9587e402eae28369078b2416e`; `live-agent-execution-summary.json` and `live-agent-task-resume-result.json` |
| Real registered Codex agents on isolated writable fixture | **PASS for orchestration and scoped promotion** | Task `ft-1901a4e91d0b4407a9b680ce5467d301`; `visual-live-task-result.json`, events, commit journal, and process logs |
| Visual verification of the promoted fixture design | **PARTIAL / not accepted** | Screenshot was captured before final promotion and shows the pre-redesign horizontal form at 390px; details below. |
| Codex Desktop UI tool discovery and call | **NOT VERIFIED** | No UI automation was used; test was through Fiola stdio JSON-RPC plus Codex CLI. |
| Multi-hour uninterrupted execution or machine reboot recovery | **NOT VERIFIED** | Longest controlled lifecycle fixture was over 61.5 seconds. Worker death and MCP connection loss were tested separately. |

The final full suite ran **120 tests in 112.301 seconds, exit code 0**. Exact command:

```powershell
python '.fiola\runs\professional-redesign-readiness-20261212-001\scripts\run_unittest_suite.py' (Get-Location).Path tests '.fiola\runs\long-running-execution-20261213-001\final-unittest-passing-after-safe-resume.txt'
```

`python -m compileall -q fiola tests` and `git diff --check` also completed successfully. `git diff --check` printed only the repository's existing LF-to-CRLF notices for three modified files.

## Live fixture executions

### Read-only Codex task and reconnect/resume

The fixture project was created under `%TEMP%` at `C:\Users\mhtmh\AppData\Local\Temp\fiola-long-task-live-y_za5w9o`. A real `long_task_start` MCP JSON-RPC request returned task ID `ft-cf1dd5b9587e402eae28369078b2416e`; the MCP connection was closed and later reopened for status/progress/result calls. Five registered agents ran with `windows.sandbox=mxc` and `read-only`: independent reviewer, product researcher, backend researcher, UI designer, and QA engineer. Each had separate process IDs and logged start/first-output/last-output/end times and exit status. Source fixture hashes remained unchanged. Implementation was skipped because writes were not authorized, so the final status is correctly `completed_with_gaps`.

This run first exposed a Fiola bug: deterministic final verification was being treated as an agent stage, so the worker returned “No registered agent was selected for stage final_verification.” The code was corrected to perform final verification in Fiola, and the same task resumed without rerunning the completed agents. The error and recovered result are both retained; the earlier result was not overwritten.

### Writable design fixture

A second isolated calculator fixture was created under `%TEMP%` at `C:\Users\mhtmh\AppData\Local\Temp\f-fc6e1d04`. Fiola ran analysis, planning, UX research, design, implementation, testing, visual QA, and final verification. The writer was `fiola_frontend_architect`; read-only review/QA used the official registered agents. Final verification promoted only `index.html` and `styles.css` after hash/allowlist checks. Original and final SHA-256 values and the commit journal are embedded in the task result under `.fiola/long-tasks/ft-1901a4e91d0b4407a9b680ce5467d301/commit/`.

The visual result needs a caveat: the 390px screenshot shows the old side-by-side input/button layout, while the promoted stylesheet uses a stacked layout below 420px. The capture occurred before the final promotion; the fixture server was pointed at the task workspace only after the task had ended. This was a test setup error. The screenshot and agent response remain preserved, but Visual QA is **not counted as verified for the promoted design**. See `.fiola/runs/long-running-execution-20261213-001/visual-capture-caveat.md` and the raw task event log. This run demonstrates stage persistence and image-analysis invocation, not a valid visual acceptance of the new page.

The live Codex runs also logged non-fatal provider warnings: model-list refresh timeouts, unsupported PowerShell shell snapshots, skill icon paths rejected for escaping plugin assets, and a `legacy_notify` after-agent hook error. The agents still returned output and exited with code 0. These warnings are present in the raw process logs and are not treated as Fiola task failures.

The first expanded suite run had four errors: a local import inside `call_tool()` shadowed the module-level `get_agent` used by existing tools. That import was removed, the affected MCP/visual tests passed, and the final full suite passed 120/120. The first visual-server switch command also produced a manifest with `serving_workspace: null`; the corrected server manifest is preserved separately. Neither earlier failure was replaced or deleted.

## Error classification and limits

- **Codex MCP timeout:** confirmed from the 300-second Codex Desktop call records.
- **Fiola internal timeout:** not reached in the original incident. Each long-task stage still has a bounded timeout (30–1,800 seconds); it is not increased automatically.
- **Runtime failure:** not proven for the original incident. New live subprocesses recorded exit codes and process state; an earlier task's final-verification failure was a real Fiola defect and was fixed.
- **Long-term durability:** task state and artifacts survive MCP connection loss and worker process loss. A task still requires the user/Codex to reconnect and call status/resume; the system does not claim automatic recovery after Windows reboot, disk loss, or project-folder deletion.
- **Storage:** project-local SQLite and artifacts grow with task output. No cleanup policy was added; users should retain or remove completed task directories according to their local retention needs.
- **Visual input:** `visual_url` must serve the task's intended workspace/revision. Fiola cannot infer that an unrelated local server points at a previous build; the fixture demonstrates this boundary.

## Changed files

- `fiola/long_tasks/store.py` — SQLite schema, task events, persistence helpers.
- `fiola/long_tasks/manager.py` — detached worker launch, status/progress/result/resume/cancel, safe process identity handling.
- `fiola/long_tasks/worker.py` — staged workflow, process logging, isolated workspace, checkpoints, recovery, visual QA, and journaled promotion.
- `fiola/orchestration/runtime.py` — subprocess and progress callbacks for durable execution logs.
- `fiola/mcp_server.py` — six MCP tools plus task workflow instructions.
- `pyproject.toml` — package discovery includes `fiola.long_tasks`; version remains 2.1.2.
- `tests/test_long_tasks.py`, `tests/long_task_fixture_worker.py`, `tests/test_orchestration_mcp.py` — lifecycle, protocol, recovery, and regression coverage.

All run-specific logs and fixtures are under `.fiola/runs/long-running-execution-20261213-001/` or the referenced `%TEMP%` fixture directories. No RSHQ files, global Codex settings, or project Codex settings were modified.
