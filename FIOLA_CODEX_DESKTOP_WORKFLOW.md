# Fiola redesign workflow in Codex Desktop

This guide is for a project the user has opened in Codex Desktop. Fiola must resolve and verify that workspace before it reads references or makes changes.

## 1. Connect the project

From a terminal whose current directory is the target project, review the project-scoped setup preview and apply it:

```powershell
fiola setup --scope project --platforms codex --install
```

If the `fiola` command is not on `PATH`, use the Python launcher supported by your installation, for example `py -3 -m fiola.cli setup --scope project --platforms codex --install`.

Project scope creates Fiola-owned skills under `.agents/skills/`, Codex role files under `.codex/agents/`, and a Fiola MCP entry in `.codex/config.toml`. The generated project MCP entry uses the target workspace as its `cwd`; it does not pin the user's global Codex configuration to one project. Codex only loads project-level configuration for a trusted project. Review Codex's trust prompt in the app, reload/restart the project if needed, then check **Settings → MCP servers** or `/mcp`. The file existing on disk does not prove it was loaded. [Codex MCP documentation](https://developers.openai.com/codex/mcp) explains project configuration and MCP server settings; the [configuration reference](https://developers.openai.com/codex/config-reference) documents `cwd` and `tool_timeout_sec`.

After reload, ask Codex to call Fiola's `project_analyze` and check that the returned `root` is exactly the open project. Stop if it names the Fiola source repository or another directory.

## 2. Supply reference images

Two supported options:

- Put raster references in the project, preferably under `design-references/`. Ask Fiola to call `reference_image_discover`, then select the relevant workspace-relative paths.
- Attach images to the Codex conversation. The host must inspect the actual attached image blocks and provide image-specific observations; filenames or CSS are not visual evidence.

For files, call `reference_image_handoff` with the selected paths. It validates that the paths remain in the current project, checks file signatures and dimensions when Pillow is available, and returns actual image blocks with SHA-256 metadata. Inspect each image separately before calling `reference_analysis_submit`. For several images, record both shared patterns and their distinct visual choices. Set `color_priority` and `overall_direction_priority` explicitly when the user has expressed a preference. Fiola records submitted findings, but it cannot attest which host model produced them.

## 3. Give Fiola one complete brief

Paste the prompt in [FIOLA_REDESIGN_EXECUTION_TEMPLATE.md](FIOLA_REDESIGN_EXECUTION_TEMPLATE.md) and fill in its scope, references, existing behavior, and acceptance conditions. Name the allowed write paths. For example, a frontend-only redesign should preserve backend/API files and identify the frontend paths the writer may change.

In one Codex request, ask it to coordinate the stages below. Codex may need several Fiola MCP calls while it carries out that one request:

1. Run `project_analyze`, `project_get_features`, `project_get_api_map`, and `reference_image_discover` where relevant.
2. Run up to two focused read-only research agents in parallel; ask them to return file and line evidence.
3. Synthesize a project plan, API contract, UX direction, and checks before writing.
4. Run one registered writer through `team_run`, with `writable=true`, `max_parallel=1`, a scope such as `frontend-only`, and explicit `write_paths`. For a Codex invocation, Fiola can pass `windows.sandbox=mxc` per invocation without changing global `config.toml`.
5. Run the project's real checks and start the local application. Use Playwright or the project's browser tools for interactions.
6. Capture screenshots with `visual_check`/`fiola visual capture`, then request `visual_review` or use `visual_review_handoff`. These are separate steps: browser geometry checks are not visual image analysis.
7. Run a separate read-only `fiola_independent_reviewer`. If it finds a concrete issue, send it to one writer, then repeat the affected tests and screenshots.
8. Finish with paths to reports, logs, screenshots, hashes, commands, and any blocked checks.

The MCP writer policy uses a disposable copy for restricted writes and promotes only allow-listed paths after checking that the source project did not change concurrently. It does not bypass the Codex sandbox or host approvals. Review `.fiola/runs/` records and the project's own test output; an agent's exit code is not proof that the product works.

## 4. Check progress and results

Useful checks inside the open workspace:

- `/mcp` or **Settings → MCP servers**: Fiola is loaded and its tools are available.
- `project_analyze`: returned `root` matches the open project.
- `reference_image_discover` and returned image blocks: the images are actually present and delivered.
- `.fiola/runs/<run-id>/report.md` and `results/*.json`: each agent's status, command, sandbox mode, timestamps, errors, and output.
- `.fiola/visual/<run-id>/report.json` and `.png` files: browser metrics and the exact screenshots reviewed.
- `visual-review.json`: structured image observations, screenshots and provider status.
- File hashes or a version-control diff: only allowed paths changed, and preserved API/backend files stayed intact.

## Limits established in Fiola's acceptance run

The local Fiola MCP protocol, Codex CLI team runs, restricted frontend promotion, browser tests, and Codex image-review CLI path were exercised on temporary Windows fixtures. The Codex Desktop workspace UI was not automated in that run. Treat Desktop agent/skill visibility and tool invocation as **not verified** until the user checks them inside the actual app. A local stdio probe or a successful Codex CLI run is not a Desktop UI pass.
