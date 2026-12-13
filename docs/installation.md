# Installation

Fiola's Python CLI package targets Windows, macOS, and Linux with Python 3.10+. The CLI has no required third-party runtime dependencies; a working Python SQLite build is required. Native host loading and installers have not been smoke-tested on all three operating systems.

## Windows PowerShell

See the focused [Windows guide](windows-installation.md).

```powershell
py -3 --version
py -3 -m pip install .
fiola --help
fiola setup
```

If the `fiola` script is not on `PATH`, use `py -3 -m fiola.cli`. For development use `py -3 -m pip install -e .`.

## macOS / Linux

Use the focused [macOS](macos-installation.md) or [Linux](linux-installation.md) guide for that platform.

```bash
python3 --version
python3 -m pip install .
fiola --help
fiola setup
```

If using a managed Python installation, create and activate a virtual environment first. `fiola setup` begins with discovery and a dry run; explicitly pass `--install` to apply the selected integration. `fiola doctor` inspects the target project and runtime. Detection does not prove that a host loaded Fiola files.

From the source checkout, optional visual checks require Playwright and its browser: `python -m pip install -e ".[visual]"` followed by `playwright install chromium`.

## Upgrade / remove

Update by installing the new package from its trusted release/source. Remove the CLI with `python -m pip uninstall fiola-studio`. Use [uninstall guide](uninstall.md) to disconnect native integrations. Project data under `.fiola/` remains until manually removed. Automatic updates and standalone OS installers are not included.
