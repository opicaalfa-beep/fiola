# Antigravity CLI

Fiola detects the official `agy` command when available. Headless sessions use `agy -p` with JSON output and a bounded print timeout. Run `fiola team run "Audit this project" --provider antigravity --mode audit`. Check the saved team report and provider status. Antigravity may soft-deny tools under its default permissions; Fiola reports `WAITING` as `blocked`, not successful completion.

See Google's current [headless CLI guide](https://antigravity.google/docs/cli/headless/) and [subagent guide](https://antigravity.google/docs/subagents/).
