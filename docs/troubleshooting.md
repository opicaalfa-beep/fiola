# Troubleshooting

## `fiola` is not recognized

Use `py -3 -m fiola.cli ...` on Windows or `python3 -m fiola.cli ...` on macOS/Linux. Ensure the same Python installation received the package.

## A platform is missing

Run `fiola integrations`. CLI detection uses executable lookup; desktop detection checks a small set of known Windows install paths and is not exhaustive. Install/sign in to the host, then rerun discovery. Native file preparation can be performed even when a host runtime is unavailable, but host loading must be verified in that app.

## MCP tools are not visible

Run `fiola connect <platform> --scope project --yes` from the target project (or use global scope). Review the emitted config path, restart/reload the host, then inspect its MCP status. `configured_not_runtime_verified` means exactly that. If a `fiola` MCP server already exists with different settings, Fiola refuses to replace it; resolve the conflict deliberately.

## A team run is blocked

Check `fiola integrations`, the provider's CLI login, and `.fiola/runs/<id>/report.md`. A model can exit successfully while telling Fiola it could not inspect the workspace; the report records that as `blocked`. Antigravity `team run` requires the official `agy` CLI and may return `blocked` when host permissions soft-deny tools.

## Visual capture is blocked

Install the optional visual extra and Chromium. Local addresses are allowed for a requested localhost target. For a public site, pass `--allow-remote`; private or reserved network targets still fail. A missing browser/runtime or navigation error does not count as a pass.

## Setup asks questions in a script

Non-interactive mode requires explicit `--scope` and `--platforms`. `fiola setup` without `--install` only previews the changes. Project/global connection writes require the explicit setup install flag or `connect --yes`.
