# macOS installation

macOS is a supported Python package target, not a separately packaged or smoke-tested app installer. Until a release is published, download/clone the trusted source and install from its project directory. Install Python 3.10+ and SQLite support, then:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
fiola doctor --deep
fiola setup
```

Review the dry-run preview before applying native integration files. Restart each selected host and verify its own MCP/agent status. See the [common installation guide](installation.md) and [uninstall](uninstall.md).
