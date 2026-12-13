# Fiola MCP server

`fiola mcp-serve` implements a local JSON-RPC MCP server over stdio. It handles protocol initialization, tool listing, and calls without requiring the optional MCP Python SDK. When configured by `fiola connect`, the host launches the current Python interpreter with `-m fiola.cli mcp-serve`.

The tools cover local memory, saved workflow state, project inventory/page/API hints, role lookup/delegation, quality discovery, responsive browser capture and screenshot review, bounded credential-pattern scanning, explicit-list feature parity, and release readiness gates. Descriptions and outputs mark inferred candidates and checks that were not run.

Project tools resolve the root from `FIOLA_PROJECT_ROOT` or the host process working directory. In Codex Desktop, use the project-scoped connection so MCP `cwd` matches the open project and verify the root with `project_analyze`. `reference_image_discover` returns paths and sizes only; `reference_image_handoff` validates selected files and returns their actual bytes as MCP image blocks. `reference_analysis_submit` records the host's per-image observations and reference priorities without claiming provider identity.

Workflow IDs are validated and constrained to `.fiola/runs`. Agent delegation invokes real installed Codex, Claude Code, or Antigravity CLIs. `team_run` permits read-only parallel work and one writer; restricted writes run in a disposable copy and promote only explicitly allowed paths after conflict checks. It does not execute arbitrary shell commands from a tool request. The `visual_review` tool accepts saved screenshots under `.fiola/visual` and records image hashes, model output and structured-output validation; it reports blocked if the provider cannot inspect them. `visual_review_handoff` returns actual screenshot images to the current host for its own image analysis. Browser layout metrics do not constitute image interpretation. The security scan reads bounded source extensions, skips `.env` files, and emits candidate locations with values redacted; it is not a complete secret scanner.

## Verify locally

```powershell
fiola mcp-serve
```

The server expects JSON-RPC on standard input and writes protocol messages to standard output. For automated validation run the Fiola test suite. Host-level tool discovery requires restarting/reloading the host and checking its native MCP status; local MCP protocol success is not proof of Desktop loading.

MCP entries are additive. `disconnect` removes only the entry and files recorded in Fiola's ownership manifest; modified files are retained unless the user explicitly requests `--force`. See [uninstall](uninstall.md).
