# MCP setup and verification

Fiola registers a local stdio server named `fiola`. Use `fiola setup` for a preview or `fiola connect <codex|claude|antigravity> --scope project --yes` to apply. Existing differently configured `fiola` entries are preserved and reported as conflicts. Claude global scope uses the official CLI. Verify the host's native MCP status and call `memory_search` and `memory_write`; `fiola doctor --deep` independently checks the local MCP transport and memory round-trip. The server does not bind a public network port.

Disconnect with `fiola disconnect <platform> --scope project --yes`. See the [MCP server guide](mcp-server.md) and [security/acceptance audit](audits/fiola-2.1-platform-audit.md).
