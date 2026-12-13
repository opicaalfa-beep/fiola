# Claude Code CLI

Install Claude Code on Windows from PowerShell with the official native installer:

```powershell
irm https://claude.ai/install.ps1 | iex
claude --version
```

Alternatively, install it with `winget install Anthropic.ClaudeCode`. Open a new terminal, run `claude --version`, then start `claude` once and sign in. Git for Windows is recommended when you want the Bash tool on native Windows; Claude Code falls back to PowerShell if Git is absent.

Confirm it is detected with `fiola integrations`, then run `fiola team run "Review the backend" --provider claude --mode audit`. Global MCP registration is performed through the official `claude mcp add` and removal command. Check `.fiola/runs/<run-id>/report.md` and the CLI return state; a configured process is not proof that a review completed.

Official installation and login guidance: [Claude Code overview](https://code.claude.com/docs/en/overview).
