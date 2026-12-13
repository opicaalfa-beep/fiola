# Google Antigravity Desktop and CLI

Project connection adds `.agents/skills/`, `.agents/agents/`, and `.agents/mcp_config.json`. Global scope targets `~/.gemini/config/skills/`, `agents/`, and `mcp_config.json`. These use Antigravity's documented workspace/global discovery layout.

```powershell
fiola connect antigravity --scope project --yes
```

Fiola creates Antigravity custom subagents with mission, responsibilities, boundaries, inputs, outputs, success criteria, tool allowlists, sandbox command policy, and skill references. The headless runner uses the official `agy -p` mode when that CLI is installed. It parses JSON `status`; `WAITING`/permission soft-denials are `blocked`, and only `SUCCESS` is `completed`. The host may still soft-deny tools under its default permission policy, so review the returned status and stderr. Desktop installation does not prove that the app loaded the files. Reload Antigravity and verify agents, skills, MCP, and an actual tool call from its UI.

```powershell
fiola team run "Review this project" --provider antigravity --mode audit
```

The desktop app was detected on the development machine but not launched or smoke-tested. `agy` was not installed during this build, so headless execution is unit-tested from the documented command shape but runtime use is blocked here.

Official references: [headless mode](https://antigravity.google/docs/cli/headless/), [customization discovery](https://antigravity.google/docs/customization-discovery/), [MCP](https://antigravity.google/docs/mcp/), [subagents](https://antigravity.google/docs/subagents/), [hooks](https://antigravity.google/docs/hooks/).
