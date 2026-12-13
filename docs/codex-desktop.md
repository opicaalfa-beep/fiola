# Codex Desktop

Open the target project in Codex Desktop first. From a terminal in that same project, preview and apply the project-scoped Fiola connection:

```powershell
fiola setup --scope project --platforms codex --install
```

Review the generated `.codex/config.toml`, trust the project in Codex when prompted, then reload/restart the workspace. Verify **Settings → MCP servers** or `/mcp`, and check that Fiola's agents and skills are present in the app. Call `project_analyze` and confirm its `root` is the open workspace before any project work. A copied agent or MCP entry does not prove Codex loaded it.

For a full redesign brief, staged agent roles, project-scoped image handling, bounded write paths and verification steps, use [Fiola's Codex Desktop redesign workflow](../FIOLA_CODEX_DESKTOP_WORKFLOW.md) and [execution template](../FIOLA_REDESIGN_EXECUTION_TEMPLATE.md).

Project-local Codex configuration is loaded only for trusted projects. MCP server `cwd` and timeout behavior are documented in the official [Codex MCP guide](https://developers.openai.com/codex/mcp) and [configuration reference](https://developers.openai.com/codex/config-reference). Desktop UI discovery must be verified in Desktop; a CLI or local stdio pass is not equivalent.

See [Codex CLI](codex-cli.md) and [platform adapter details](integrations/codex.md).
