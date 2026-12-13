# Fiola professional redesign readiness

**Acceptance date:** 2026-12-13  
**Fiola version:** 2.1.2 (unchanged)  
**Environment:** Windows 11, Python 3.15.2, Codex CLI 0.172.0, Playwright installed  
**Overall status: PARTIAL**

Fiola completed a real local redesign cycle through its MCP and team execution paths on a disposable Windows fixture. It resolved the current workspace correctly, ran registered Fiola agents, limited a writer to an allow-listed frontend directory, launched and tested the resulting application, and sent real screenshots to Codex image review. The remaining acceptance gap is the Codex Desktop application itself: its workspace UI, agent/skill visibility, and user-initiated MCP call were not exercised. CLI/MCP evidence does not prove Desktop UI loading.

## Scope and safety

- Work stayed in the Fiola project and a uniquely named fixture root: `C:\Users\mhtmh\AppData\Local\Temp\fiola-redesign-fixtures-20261212-b39ae4c6`.
- No RSHQ or customer project was opened or modified. Four disposable fixtures were created: classic multi-page HTML, API-backed frontend, legacy HTML for React migration discovery, and an admin console.
- Full application work was performed only in `api-frontend-only`. The other three fixtures were used for project-root, page-candidate, and image-discovery probes; they were not redesigned or migrated.
- No global Codex settings were changed. Agents used the per-invocation `windows.sandbox=mxc` option. No `--yolo` or sandbox bypass was used.
- The project's `.git` directory is absent, so a repository diff is unavailable. The scoped execution logs and before/after SHA-256 manifest are the available write-scope evidence.

## Changes made to Fiola

| Area | Implementation |
|---|---|
| Workspace binding | Project-scoped Codex MCP configuration uses the target project as `cwd` and adds a tool timeout only to that project-scoped entry. Global Codex configuration is not pinned to a workspace. See `fiola/integrations.py:177-188`. |
| Restricted writes | MCP and CLI team execution accept explicit project-relative `write_paths`; restricted work runs in a disposable copy and promotes only allowed changes after path and concurrency checks. See `fiola/policy.py:155-220`, `fiola/cli.py:146-148`, and `fiola/mcp_server.py:387-404`. |
| Project context safety | Sensitive files are omitted from source context and inventory (`fiola/core.py`). Regression coverage was added for context selection, integration configuration, MCP orchestration, and scoped write policy in `tests/test_context.py`, `tests/test_integrations.py`, `tests/test_orchestration_mcp.py`, and `tests/test_policy.py`. |
| Reference images | Added image discovery for supported raster formats, safe image-byte handoff with hashes, and host-submitted per-image observations plus cross-image synthesis and explicit color/direction priorities. Discovery is not presented as image analysis, and Fiola records that it cannot attest which host model produced submitted findings. See `fiola/mcp_server.py:26-48,145-266`. |
| Direction and task context | Saved reference synthesis and its priorities can inform creative direction and the single registered writer's task. See `fiola/design.py:231-232` and `fiola/mcp_server.py:390-391,445-456`. |
| Visual QA | Screenshot capture metrics remain separate from image-based `visual_review` and `visual_review_handoff`. The Codex review path validates structured findings and screenshot evidence. See `fiola/mcp_server.py:98-100,516-568`. |
| Workspace feature discovery | Page candidates include root and legacy HTML pages as well as existing supported frontend types; these remain file-based candidates, not claims that a page was tested. |
| User guidance | Added [Codex Desktop workflow](FIOLA_CODEX_DESKTOP_WORKFLOW.md) and [redesign execution template](FIOLA_REDESIGN_EXECUTION_TEMPLATE.md); updated the README and relevant integration, orchestration, MCP, and visual-testing documentation. |

The version remains 2.1.2. The delivered documents and test additions are in the Fiola workspace; acceptance-run logs and screenshots are under `.fiola/runs/professional-redesign-readiness-20261212-001/`.

## Acceptance matrix

| Capability | Result | Evidence and boundary |
|---|---|---|
| Fiola local package and catalogs | **PASS** | `doctor --deep`: Fiola 2.1.2, 30 skills, 13 registered agents, 13 valid Codex agent definitions, MCP initialize/list and isolated memory round trip, 54 tools. |
| Codex Desktop loaded state and invocation | **BLOCKED / NOT VERIFIED** | Doctor detected the Desktop installation but marked its runtime `NOT_VERIFIED`. No direct Desktop UI automation or in-app observation was available. Check `/mcp`, agent/skill visibility, and invoke Fiola inside Codex Desktop using the workflow document. |
| MCP protocol and tools | **PASS (local fixture protocol)** | Doctor exercised MCP initialize/list and isolated memory round trip. The fixture harness initialized Fiola MCP, invoked tools, and shut it down; discovery calls (`project_analyze`, `project_get_features`, `reference_image_discover`) ran against each fixture root, while `team_run` was exercised against the API fixture. This does not prove Desktop loaded those tools. |
| Project root selection | **PASS (four fixtures)** | Each `project_analyze.root` matched the fixture that launched its MCP server. Page candidates were found for multi-page HTML, the API frontend, legacy HTML, and the admin console. Details: `artifacts/multifixture-mcp-probe.json`. |
| Reference image discovery and delivery | **PASS (path and bytes)** | The API fixture reference was discovered, handed off as image content, and recorded with a matching hash. A two-image synthetic reference handoff was also exercised. |
| Incoming reference analysis provenance | **PARTIAL** | Per-image findings and a synthesis were submitted and tied to handed-off image hashes. The host path reports `provider_attestation=NOT_AVAILABLE`; Fiola cannot prove which vision model authored those user/host-supplied observations. |
| Registered read-only analysis agents | **PASS (CLI/MCP team path)** | `fiola_backend_researcher` and `fiola_ux_researcher` ran in parallel with read-only sandboxing; their process windows overlapped. Run: `team-20261212-233006-117203`. |
| Registered scoped writer | **PASS (CLI/MCP team path)** | `fiola_frontend_architect` implemented the fixture via Fiola's scoped `team_run`, MXC, and `workspace-write`; writes were staged and only `web/` paths promoted. Later single-writer repairs addressed review findings, including one visual copy adjustment. Runs are retained under `artifacts/fiola-agent-runs/`. |
| Independent code review | **PASS with review limitation** | `fiola_independent_reviewer` reported the earlier P2 focus issue, P3 immediate deletion issue, and retry-focus issue resolved; the final review found no new source defect. Its own evidence quality is marked `PARTIAL` and tests `NOT_OBSERVED`; the browser/API tests below are independent executed evidence. Final run: `team-20261213-003336-145205`. |
| Frontend-only write boundary | **PASS** | Final hash check lists changes only in `web/index.html`, `web/app.js`, and `web/styles.css`; `backend/app.py`, `backend/__init__.py`, `tests/test_api.py`, and fixture `README.md` hashes are unchanged. See `fixture-scope-hash-check.json`. |
| API-backed TaskFlow fixture | **PASS** | Local FastAPI app health returned 200. API CRUD, validation, and persistence tests passed 2/2. UI exercised create, edit, delete confirmation, complete/reopen, search, and status filters against the existing API. |
| Persistence after server restart | **PASS** | Same task ID and data were read before and after stopping and restarting Uvicorn. See `artifacts/taskflow-browser/restart-persistence.json`. |
| Browser interaction and responsive checks | **PASS (30 checks)** | Playwright exercised loading/error/retry, focus restoration, CRUD, filtering, and API-backed states at 390, 768, and 1280 CSS px. No horizontal overflow, JavaScript errors, unexpected console errors, or unexpected HTTP errors. The two HTTP 503 responses were deliberately injected to test error/retry recovery. |
| Automated visual/layout inspection | **PASS (one-page fixture)** | Fiola captured responsive metrics and screenshots at 390, 768, and 1280 px. It found no overflow, interactive overlap, missing accessible names, broken images, navigation errors, or unexpected browser/network errors. Forms were validity-sampled but not submitted by the capture command; Playwright covered the real form separately. |
| Vision-based review of output screenshots | **PASS (Codex CLI image review)** | The visual reviewer received all three actual screenshot image blocks; returned hashes match the captured images. After fixing a low-severity orphaned word at 768 px, the final review found no visual findings. This was through Codex CLI/MCP, not Desktop UI. |
| React migration | **NOT TESTED** | A legacy HTML fixture was analyzed for root and page candidates only. No React migration was performed. |
| One-request orchestration inside Desktop | **BLOCKED / NOT VERIFIED** | A complete implementation required several Fiola tool calls under a coordinated acceptance harness. The documentation gives Codex a one-request workflow, but a single prompt running the entire cycle autonomously in Desktop was not proven. |
| Linux/macOS | **NOT TESTED** | This acceptance run used Windows only. |

## Commands and results

The commands below were run from the Fiola workspace unless the fixture working directory is specified.

| Command / action | Result |
|---|---|
| `python -m fiola.cli --version` | `Fiola 2.1.2`. |
| `python -m fiola.cli doctor --deep` | Exit 0; local checks PASS. Codex CLI reported `codex-cli 0.172.0`; Codex Desktop runtime remained `NOT_VERIFIED`. |
| `python -m unittest discover -s tests -v` | **109/109 passed**; baseline before this work was 97/97. Log: `artifacts/fiola-unittest-acceptance-final.txt`. |
| `python -m compileall -q fiola tests` | Exit 0. Log: `artifacts/compileall-final.txt`. |
| Fixture: `python -m unittest discover -s tests -v` | **2/2 passed** (`test_health_and_crud`, `test_validation_and_persistence`). Log: `artifacts/taskflow-api-tests-acceptance-final.txt`. A Starlette `httpx` deprecation warning appeared; it did not fail the tests. |
| Fixture server: `python -m uvicorn backend.app:app --host 127.0.0.1 --port 18765` | Started successfully; `GET /api/health` returned 200. The acceptance harness terminated the server after checks; its process exit 1 is expected from termination, with startup/request output retained in `artifacts/taskflow-browser-final/uvicorn.log`. |
| `python .fiola/runs/.../scripts/full_visual_acceptance.py <fixture-root> <artifact-dir> 18765` | **PASS**; Playwright reported 30/30 checks; Fiola visual capture reported PASS. Exact event times and subprocess metadata are in `artifacts/taskflow-browser-final/full-visual-acceptance.json`. |
| `python -m fiola.cli visual capture http://127.0.0.1:18765 --widths 390 768 1280 --max-pages 8` | Exit 0 and PASS. It collected responsive browser metrics and screenshots; it does not itself perform image understanding. |
| Fiola MCP `team_run` and `visual_review` JSON-RPC harnesses | Actual registered Codex agent processes started with per-call `-c windows.sandbox=mxc`; read-only or workspace-write mode matched each phase. Raw request/response data and process logs are retained in `artifacts/fiola-agent-runs/`, `artifacts/frontend-release-review/`, and `artifacts/taskflow-browser-final/`. |

The initial fixture baseline recorded Codex as 0.177.1, while the later exact shim/environment capture used for final acceptance reports 0.172.0. These snapshots are inconsistent. Use 0.172.0 as the final environment capture; do not infer the earlier version was used by all runs. Agent run records preserve their actual executable paths and arguments.

## Evidence index

All durable acceptance artifacts are under `.fiola/runs/professional-redesign-readiness-20261212-001/`:

- `WORK_BRIEF.md`, `fixtures.json`, `fixture-source-before.json`, and `fixture-scope-hash-check.json` — scope, fixture roots, baseline hashes, and protected-path check.
- `artifacts/environment-final/` — OS/runtime, exact CLI versions, and deep doctor output.
- `artifacts/multifixture-mcp-probe.json` — workspace roots, page candidates, and image discovery per fixture.
- `artifacts/analysis-team/` and `artifacts/fiola-agent-runs/` — raw Fiola MCP/team responses, agent reports, commands, timings, and process logs.
- `artifacts/reference-analysis-report.md`, `artifacts/multi-reference/`, and reference handoff images — reference-image transfer and submitted analysis evidence.
- `artifacts/taskflow-api-tests-acceptance-final.*`, `artifacts/taskflow-browser-final/`, and `artifacts/taskflow-browser-pre-wrap-fix/` — API test output, final E2E records, screenshots, browser metrics, image review, and preserved pre-fix visual finding.
- Screenshots: `artifacts/taskflow-browser-final/taskflow-390.png`, `taskflow-768.png`, and `taskflow-1280.png`; matching SHA-256/size records: `artifacts/taskflow-browser-final/screenshot-sha256.json`.

## Warnings and remaining work

- Codex agent processes emitted non-fatal warnings about PowerShell shell snapshots not being supported and an `after_agent` notification hook hitting Windows' filename-length limit. Agents still completed and returned results; raw warnings remain in their run logs.
- The installed Desktop app was detected, but the active Codex Desktop workspace was not opened and verified in-app. This is the main remaining acceptance step: follow [FIOLA_CODEX_DESKTOP_WORKFLOW.md](FIOLA_CODEX_DESKTOP_WORKFLOW.md), inspect `/mcp`, verify `project_analyze.root`, then invoke one read-only Fiola tool and one registered agent from Desktop.
- The one fully implemented fixture was intentionally small and API-backed. React migration and full redesign of all four fixture archetypes remain untested; they must not be inferred from page discovery alone.
- No Training Engine or Continuous Learning work was started. No version bump was made.
