# Fiola 2.1 platform audit and acceptance

Date: 2026-12-11. Workspace: Windows, Python 3.15.2. Evidence below comes from the commands noted; a prepared host file is not evidence that a desktop app loaded or invoked it.

## Audit findings and changes

- **Catalogs:** 30 skills and 13 agents remain. Skill files carry frontmatter and instructions. Generated platform agent definitions now include duties, boundaries, inputs, outputs, success criteria, tool policies, and native skill references. Codex TOML is parsed by `doctor --deep`.
- **Adapters:** Codex, Claude Code, and Antigravity each have project/global file layouts and reversible manifests. Integration preview is dry-run; apply is idempotent and conflict-aware; selected catalog changes remove only unchanged Fiola-owned files. A changed, no-longer-selected file blocks cleanup. MCP entries preserve unrelated servers. Claude global MCP uses `claude mcp` rather than editing private host state. Codex honors `CODEX_HOME`; Claude file discovery honors `CLAUDE_CONFIG_DIR`.
- **Runtime:** bounded parallel read-only sessions, single-agent write runs, timeout/cancel, retry, continuation run, atomic state/result files, and output status/type/size validation are implemented. Provider sessions are not proof of desktop subagent loading. Cross-agent writes are intentionally serialized by permitting only one selected writer.
- **MCP and memory:** stdio server is local to the host process; deep doctor checks initialize, tools/list, memory_write, and memory_search round-trip in a disposable directory. SQLite memory and prior versions are retained. Secret redaction is best effort, so secrets must not be put in memory.
- **Visual checks:** optional Playwright captures the seven requested widths, follows same-origin anchors up to a cap, checks overflow/visible-control overlap/accessibility-name heuristics/broken images and browser errors, and saves report plus screenshots. Forms/buttons are inventoried but not activated/submitted. A separate MCP `visual_review` tool requests image review from the UI specialist CLI and records `COMPLETED` or `BLOCKED`; no visual model was run in this environment.
- **Configuration and packaging:** Fiola-only settings remain in `.fiola`; project/global integration manifests and backups are separate. Setup previews and initializes project/global SQLite memory scope. `uninstall` can disconnect and optionally remove the Python package while retaining memory/history. Python package is 2.1.0; there is no standalone installer or updater.

## Local acceptance evidence

| Test | Status | Evidence |
|---|---|---|
| Python/package and catalog | PASS | `python -m fiola.cli doctor --deep`: Python 3.15.2; 30 valid skills; 13 agents; 13 parseable Codex TOML files; Claude/Antigravity metadata checks pass |
| Wheel build and clean target install | PASS | `pip wheel . --no-deps`; installed wheel in a temporary target; `Fiola 2.1.0`, deep doctor, selected setup, project-memory initialization, and disconnect all passed. Separate clean-wheel tests confirmed native Claude/Antigravity agent metadata is packaged and installed. |
| Isolated MCP connection and tool invocation | PASS | Deep doctor: stdio initialize + tools/list; 28 tools; memory write/search returned the probe value |
| Project memory read/write | PASS | Isolated round-trip in deep doctor; memory unit tests cover SQLite/version history |
| Codex CLI detection | PASS | `codex-cli 0.172.0` detected |
| Codex desktop detection/loading | BLOCKED | Desktop executable not detected; no app runtime test |
| Claude Code CLI/Desktop | BLOCKED | CLI and desktop not detected; native app tests blocked |
| Antigravity desktop detection | PASS | Executable detected at known install path |
| Antigravity CLI/delegation | BLOCKED | `agy` not installed; command schema/status parser unit-tested only |
| Platform skill/agent files | PASS (file-level) | Project integration tests verify selection, install, idempotence, removal, and user-edit preservation; does not prove app loading |
| Host MCP connection/tool invocation | BLOCKED | No host UI/runtime smoke test available; local MCP itself passes |
| Runtime retry/resume/cancellation | PASS (simulated provider boundary) | Unit tests inject transient failure and partial run; verify retry, unfinished-agent continuation, and cancellation of a local parent/child process |
| Parallel task bound | PASS | Mocked parallel run reaches but does not exceed configured max_parallel=2; concurrent write delegation is rejected |
| Visual capture/responsive | BLOCKED | Playwright absent; guard and URL security tests pass; no screenshots were captured |
| Disconnect/rollback | PASS (file-level) | Integration tests cover MCP coexistence, idempotence, owned-file removal and preservation of edits |
| Package uninstall | NOT RUN | Command supports `--package`; intentionally not run against the active development install |
| Full provider-backed E2E across platforms | BLOCKED | Claude and Antigravity CLIs absent; a real Codex reviewer run reached its configured 8-second timeout and is recorded as `timeout`, not completion |

## Security review

- MCP serves over stdio; no network listener or public bind is configured.
- Host commands are passed as argument arrays with no `shell=True`. Agent subprocesses have timeouts and captured output; provider CLI permissions remain the final boundary. Read-only is the default; writes require one explicitly selected agent and host sandbox/permission behavior.
- Integration refuses differing pre-existing Fiola-named MCP entries. Disconnect checks hashes and retains modified files unless `--force`; backups are written before host config modification.
- Visual capture validates the initial target and each browser request, blocks private/reserved remote destinations, and allows loopback only for the explicit local target. Remote inspection is opt-in.
- Memory secret filtering is best effort; project files and prompt content are untrusted input. Fiola does not read host session databases or credentials. Findings are bounded to this code audit; this is not a third-party penetration test.

## Known gaps

- Native desktop detection, loading, MCP invocation, host agent execution, and hooks/rules must be smoke-tested on each installed host. Fiola does not install hooks or host instruction/rule files.
- Windows wheel installation into an isolated Python target was tested, not a signed standalone installer. Linux/macOS code paths are documented but not executed here.
- No model-backed full product build was accepted as an E2E pass. Visual interactions are not submitted; AI visual review is not invoked.
- Concurrent write conflict detection is achieved by a single-writer policy, not filesystem locking across separate Fiola processes. Do not launch separate simultaneous write sessions on the same project.
