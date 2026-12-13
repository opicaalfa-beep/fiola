# Windows installation

Fiola is currently distributed as a Python CLI package; a signed Windows installer is not included.

1. Install Python 3.10 or newer from the official Python distribution, with the launcher enabled.
2. In PowerShell, install Fiola from its trusted release or source folder: `py -3 -m pip install .`.
3. Run `fiola doctor --deep`, then `fiola setup` to preview detected platforms and select scope, skills, agents, MCP, local SQLite memory, and permissions.
4. Apply only after reviewing the preview: `fiola setup --scope project --platforms codex --install` (replace platform/scope as needed).
5. Restart the host app and verify its native agent/skill/MCP status. See [Codex](integrations/codex.md), [Claude](integrations/claude.md), [Antigravity](integrations/antigravity.md).

Uninstall native integrations with `fiola uninstall --scope both --yes`; add `--package` to remove the installed Python package too. Memory and run history are preserved.

## Verification status (2026-12-12)

The 2.1.2 wheel was built and installed into a new temporary Windows virtual environment. Setup, deep Doctor, project memory, stdio MCP initialize/discovery/invocation/shutdown, Repair, and Uninstall with byte-for-byte restoration of a pre-existing Codex config passed. Evidence is in `.fiola/acceptance/2026-12-12/new-user/final-results.json`.

The 2.1.2 package was also installed in the current user's Python user site, replacing 2.1.1 after a backup was saved. Running `python -m fiola.cli --version` and MCP discovery from outside the development folder reported 2.1.2 and all 31 tools, including the new probe and visual handoff tools.

`fiola.exe` is installed under `%APPDATA%\Python\Python315\Scripts`, which is not on this user's PATH. The PATH was left unchanged; use `py -m fiola.cli` or add that Scripts directory through Windows Environment Variables after the user approves. No standalone installer or shortcut is included. Linux and macOS installation were not tested.
