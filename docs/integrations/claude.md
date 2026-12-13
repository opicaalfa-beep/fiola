# Claude Code Desktop and CLI

Project connection adds `.claude/skills/`, `.claude/agents/`, and `.mcp.json`. Global connection adds files under `~/.claude/`; global MCP registration uses the official `claude mcp add --scope user` command. Fiola refuses to overwrite an existing differently configured `fiola` MCP server.

```powershell
fiola connect claude --scope project --yes
fiola team run "Inspect backend risks" --mode audit --provider claude
```

The CLI must be installed/authenticated for managed CLI runs and global MCP registration. In Claude Code Desktop, reload/restart and verify agents, skills, and MCP with Claude's native UI/status. Claude Code was not detected in the build environment, so no host runtime test passed.

Official references: [Claude Code subagents](https://code.claude.com/docs/en/sub-agents), [Claude Code skills](https://code.claude.com/docs/en/skills).
