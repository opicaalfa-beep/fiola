# Uninstall and repair

Disconnect integrations and keep memory/history with:

```bash
fiola uninstall --scope both --yes
```

Add `--package` to also uninstall the current `fiola-studio` Python distribution after all selected integrations disconnect cleanly.

Remove native integration files per platform and scope:

```powershell
fiola disconnect codex --scope project --yes
fiola disconnect claude --scope global --yes
```

The integration manifest records files Fiola created and their hashes. Disconnect removes unchanged owned files and Fiola's own MCP entry, while retaining files that were modified or that predated the connection. Review any `preserved_user_files` in the result. `--force` removes modified owned files and should only be used after reviewing them.

Project data, memory, and workflow history in `.fiola/` are kept. Remove that directory yourself only if you also intend to delete project memory and saved evidence. The CLI currently provides integration repair through `fiola repair <platform> --scope <scope> --yes`; there is no separate global standalone installer repair or updater.

Global Claude MCP uses Claude's official CLI registration. If Fiola cannot remove that registration because Claude CLI is unavailable, install/login to Claude Code and use `claude mcp remove fiola --scope user`.
