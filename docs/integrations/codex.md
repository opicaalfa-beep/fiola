# Codex Desktop and CLI

Fiola's project connection prepares `.agents/skills/`, `.codex/agents/*.toml`, and `.codex/config.toml`. The project-scoped MCP entry includes the project root as its working directory, so calls from an open Codex project resolve to that workspace. Global scope targets `~/.agents/skills/`, `~/.codex/agents/`, and `~/.codex/config.toml`; it does not pin the MCP process to a single project root.

```powershell
fiola setup --scope project --platforms codex --install
fiola team plan "Review the new feature" --mode feature
fiola team run "Review the new feature" --mode audit --provider codex
```

Codex project configuration is trust-gated. After connecting, trust the project in Codex, reload, and verify its native agent, skill and MCP listings in the app. The current [Codex MCP documentation](https://developers.openai.com/codex/mcp) describes MCP server configuration and app settings. The [configuration reference](https://developers.openai.com/codex/config-reference) documents `cwd` and `tool_timeout_sec`; Fiola's project-scoped config uses an invocation timeout suitable for its bounded agent runs. Do not change the user's global Codex configuration to switch between project roots.

For restricted project edits, `team_run` can use Fiola's disposable workspace policy: set one writer, name an explicit scope and project-relative `write_paths`, and review the promotion record. Parallel readers remain read-only. Codex's own sandbox and app approvals still apply.

Image references use `reference_image_discover` and `reference_image_handoff`; Codex must inspect the returned image blocks before findings are submitted. Visual metrics and screenshot-based review are separate. A successful CLI command or MCP file setup does not establish that Codex Desktop loaded the integration.

See the practical [Desktop redesign workflow](../FIOLA_CODEX_DESKTOP_WORKFLOW.md), [MCP server](../mcp-server.md), and [visual checks](../visual-testing.md).
