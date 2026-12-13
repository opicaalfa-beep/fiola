# Live integration acceptance

## Codex Desktop

The app UI is not automatable in this environment, so the last host discovery check must be run in Codex Desktop itself. After installing Fiola 2.1.2, restart Codex Desktop or reload its Fiola MCP server, open this project, and confirm `fiola_integration_probe`, `visual_review_handoff`, and `visual_review_submit` appear in the MCP tool list.

In a terminal opened at the project root, run:

```powershell
fiola verify --interactive
```

If the `fiola` command is not on PATH, use `py -m fiola.cli verify --interactive`. Copy the one-time `session_id`, `nonce`, and `platform` printed by the CLI. In the Codex Desktop chat for this project, invoke `fiola_integration_probe` with exactly those three values. The CLI waits for that live MCP call, validates the nonce and returned result, and prints the status. The probe uses and removes a temporary memory workspace; do not call `memory_write` for this check. A result of `BLOCKED` means the host identity was not present or did not identify the selected platform. A result of `FAIL` points to a local registry/config/memory check that needs repair. A timeout means the desktop tool call did not arrive; it is not a pass.

The result includes the app identity as sent during MCP `initialize`, Fiola version, MCP call, temporary memory round trip, Skills and Agents registry, project context, and the configured integration manifest/server command. It does not infer that the app loaded files from their mere presence.

## Visual review in a vision-capable host

1. Capture with `fiola visual capture <local-url>` or the MCP `visual_check` tool. This produces automated browser metrics and PNG screenshots.
2. Call `visual_review_handoff` with the report path. The MCP response contains the actual PNG image content. Ask the host model to inspect those images, tie each observation to the supplied screenshot ID, and distinguish visual observations from the automated metrics.
3. Submit only image observations using `visual_review_submit`, with the handoff `review_id` and findings (`screenshot_id`, `issue`, `severity`, `recommendation`). Fiola saves the findings and creates one Markdown repair task per finding under `.fiola/visual/fix-tasks/`.
4. Apply the repair tasks, capture again, then call `visual_review_handoff` with both `report_path` and `baseline_report_path`. The host receives both before and after images for visual comparison.

Submission records that images were handed to the host, but Fiola cannot independently prove the model's reasoning. If the host cannot view the attached images, stop and record `BLOCKED`; do not submit inferred design findings.

## Antigravity

The current Antigravity documentation accepts workspace `AGENTS.md` as an always-on rule file. It also recognizes `.agents/rules/*.md`, which require YAML `trigger` frontmatter. Fiola already has a canonical root `AGENTS.md`; a separate rules bundle is unnecessary and would duplicate policy. Check **Customizations** in the Antigravity App for the project and verify Agents, Skills, Rules and MCP entries. Then call a Fiola MCP tool and test memory read in the app. If the app is not available to inspect, record those runtime items as `BLOCKED` rather than relying on generated files.

Official references: [Customization discovery](https://antigravity.google/docs/customization-discovery/) and [Rules](https://antigravity.google/docs/rules/).

## Windows PATH and installation

No PATH change is applied automatically. To inspect the Python user Scripts directory, run:

```powershell
$Scripts = Join-Path (py -c "import site; print(site.USER_BASE)") 'Scripts'
$Scripts
```

If the user approves adding that directory to their user PATH, add it through Windows **Environment Variables** and open a new terminal. A signed standalone installer is not shipped; users currently need Python and the Python package workflow. Linux and macOS installers have not been tested.

