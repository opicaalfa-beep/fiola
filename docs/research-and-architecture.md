# Fiola 2.1 architecture and research

The integration choices were checked against official platform documentation. File formats and config paths inform Fiola's adapters; they do not prove that a host app discovers a connected installation. Current capability status is reported by `fiola integrations` and remains platform/runtime specific.

## Architecture decisions

| Area | Decision | Limit |
|---|---|---|
| Native skills/agents | Generate host-specific skill and role files using each host's documented conventions | Must reload host and verify discovery there |
| Managed agent runs | Invoke installed Codex, Claude Code, or official Antigravity CLIs; use real subprocess sessions | No API runner, token metering, or automatic merge |
| Concurrency | Run bounded read-only specialist sessions in parallel; require one explicit agent for writes | No cross-worktree conflict resolution |
| MCP | Local stdio JSON-RPC server for memory, workflows, project hints, delegation, and quality tools | Host MCP visibility needs a separate app-level check |
| Memory | Project/global SQLite, lexical ranking, provenance, version history, JSON interchange | No embedding/semantic retrieval; redaction is best-effort |
| Visual checks | Optional Playwright screenshots and browser metrics with restricted target URLs; optional CLI-backed visual-review tool | No button/form submission, automatic app startup, or auto-fix loop |
| Configuration | Fiola settings stay in `.fiola/config.json`; host settings receive additive Fiola entries | No standalone installer/updater; host runtime verification remains manual |
| Distribution | Python package and cross-platform CLI source | Standalone installers and cross-platform smoke tests not completed |

## Official documentation reviewed

- [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents?surface=app&translationFallback=zh-Hans) and [Codex advanced configuration](https://learn.chatgpt.com/docs/config-file/config-advanced): native agent definitions, project/user configuration, MCP and settings.
- [Claude Code subagents](https://code.claude.com/docs/en/sub-agents) and [Claude Code skills](https://code.claude.com/docs/en/skills): role and skill file conventions.
- [Antigravity customization discovery](https://antigravity.google/docs/customization-discovery/), [MCP](https://antigravity.google/docs/mcp/?authuser=4), and [subagents](https://antigravity.google/docs/subagents/?app=cli): native workspace/global directories, MCP, and agent invocation.
- [Agent Skills specification](https://agentskills.io/specification): interoperable skill directory/frontmatter format.

## Verification snapshot

The 32-test project suite validates local CLI, configuration, integration config mutation/removal, MCP protocol/tool operations, workflow persistence, orchestration retry/resume/cancellation/concurrency, visual-review boundaries, and visual URL guards. A 2.1 wheel was installed in an isolated target and passed deep doctor plus setup/disconnect. It does not replace a target desktop application smoke test. A real Codex CLI reviewer task reached its configured 8-second timeout and is blocked; Antigravity Desktop was detected but not opened or smoke-tested; Claude Code was not detected. Playwright/browser execution, desktop MCP discovery, all-OS installation, and benchmark comparisons were not completed.

Fiola's current environment is Windows with Python 3.15. No standalone Windows installer, macOS package, Linux system package, updater, provider API-key vault, or benchmark telemetry collection is included.
