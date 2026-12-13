# Agent orchestration

Fiola offers two execution paths: ask a native host (Codex, Claude Code, or Antigravity) to use the installed Fiola role and skill files, or use `fiola team run` to start real Codex, Claude Code, or Antigravity CLI sessions.

## Managed CLI runs

`fiola team plan` uses project architecture signals and task scope when run inside a project. `fiola team run` builds one incremental metadata index and one shared context packet for the task, then gives each selected role the same bounded project context alongside its own instructions and skills. Only relevant paths, short memory excerpts and non-expired source-backed research are included; source contents are not copied into the index. The user task and agent instructions are never truncated to fit a context budget. MCP `team_run` uses the same registered runtime. For redesigns, run focused read-only research first, synthesize before editing, invoke one writer, verify the result, then use a separate read-only reviewer; a repair is another single-writer run.

Context sizes use a documented UTF-8-bytes/4 estimate unless the provider reports explicit usage counters. Fiola does not call estimates actual token usage or claim savings without a measured comparison. Human team reports contain bounded excerpts; each complete agent output remains in `.fiola/runs/<run-id>/results/<agent>.json`. Independent research agents run in a bounded thread pool. Their prompts have read-only permissions by default. `--write` requires exactly one explicit agent ID. MCP `team_run` supports restricted transactional promotion with `write_scope` and explicit project-relative `write_paths`; the agent edits a disposable copy, and Fiola blocks promotion if any changed path is outside the allow-list or if the source changes concurrently. Fiola does not merge concurrent writes, create Git worktrees, or claim model-level conflict resolution.

```powershell
fiola team plan "Plan a mobile redesign" --mode redesign
fiola team run "Inspect the auth implementation and report risks" --mode audit --max-parallel 3
fiola team run "Implement the reviewed migration" --agents fiola_backend_architect --write
fiola team run "Review the API and tests" --mode audit --context-token-budget 2400 --agent-context-token-budget 8000
```

Codex runs use `codex exec` with a read-only or workspace-write sandbox. Claude uses print mode with plan or accept-edits permission mode. Antigravity uses the official `agy -p` JSON mode and maps permission soft-denials to `blocked`. All managed runs require the host CLI's own authentication. Missing CLI, timeout, nonzero exit, or an explicit pre-inspection block is recorded as blocked/failed/timeout, not completed.

## Native subagents

Native agent definitions are generated for each host. Their presence does not prove discovery. Connect the host, reload it, and verify its agent and MCP lists using that host's own UI/CLI. Native subagent concurrency and permission semantics remain host-controlled.

## Workflow lifecycle

The workflow CLI creates durable briefs and state in `.fiola/runs/`. MCP can update, pause/block, resume, or complete workflow records with evidence. This is persistent tracking; it is not an unattended autonomous pipeline. The user or host agent decides which phases to run and performs implementation/testing.

See [permissions](../SECURITY.md), [MCP](mcp-server.md), and [troubleshooting](troubleshooting.md).

## Project intelligence and research cache

Fiola stores a project index at `.fiola/cache/project-index.json`: relative paths, file metadata, hashes, line counts, detected manifests/languages, and architecture hints. It refreshes changed files, excludes configured generated/vendor folders, and selects a limited set of task-relevant paths. Project scale is inferred from domains, dependency breadth, integrations, deployment components and task complexity; raw file count alone is not used to choose a route. This is heuristic planning input and should be checked against source files before architectural decisions.

The SQLite research cache stores a concise summary, source references, verification time, expiry and content hash. It is an explicit cache for source-backed work, not a training pipeline or an automatic learning mechanism. Use `fiola memory research-store` / `research-search` or the MCP tools `research_cache_store` / `research_cache_search`. Expired entries are not returned to agent prompts.
