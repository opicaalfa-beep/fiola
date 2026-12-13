# Linux installation

Linux is a supported Python package target, not a separately packaged or smoke-tested desktop distribution. Until a release is published, download/clone the trusted source and install from its project directory. Install Python 3.10+ and SQLite support from your distribution, then use a virtual environment:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
fiola doctor --deep
fiola setup
```

Review the `setup` preview before using `--install`. Verify each host app's own agent, skills, and MCP status after restart. See the [common installation guide](installation.md) and [uninstall](uninstall.md).
