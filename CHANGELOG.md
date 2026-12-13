# Changelog

## 2.1.2 — 2026-12-12

- Add `fiola verify --interactive` and nonce-backed `fiola_integration_probe`; project and global memory remain untouched by the probe.
- Preserve MCP initialize client identity for host verification.
- Add MCP image handoff and submission tools that deliver actual PNG screenshots to a vision-capable host and create traceable visual repair tasks, including before/after handoff support.
- Keep automated Playwright layout checks separate from image-based findings.

## 2.1.1 — 2026-12-11

- Added Windows AppX Codex Desktop detection and setup prompt EOF defaults.
- Added structured agent execution logs with task/agent IDs, redacted command, output timestamps, exit/process state, timeout, stderr and cancellation; tightened process shutdown/reaping and reject results that admit required files could not be read even when the CLI exits zero.
- Implemented MCP shutdown/exit and added subprocess-level invocation, error, shutdown and reconnection coverage.
- Added non-submitting native form validity checks to Playwright visual reports and exact restoration of unchanged Codex config during disconnect.
- Fixed Repair status reporting and added safe user-edit preservation and forced backup/restore verification.

## 2.1.0 — 2026-12-11

- Added the official Antigravity headless CLI runner with explicit JSON status handling and blocked soft-denial reporting.
- Completed native agent metadata generation for Codex, Claude Code, and Antigravity while retaining thirty skills and thirteen agents.
- Improved selection-aware integration cleanup, custom Codex/Claude config-root handling, lifecycle output validation, retry/resume coverage, and multi-page responsive visual checks.
- Added deep isolated MCP-memory doctor checks and package removal option; host desktop loading and application runtime remain unverified where the host is unavailable.

## 2.0.0 — 2026-12-11

- Added real read-only Codex/Claude CLI agent sessions, bounded parallel research, saved result artifacts, and one-agent-at-a-time write access.
- Added stdio MCP server, reversible host integrations, project/global settings and memory, memory version history, and optional Playwright visual capture.
- Added explicit capability and verification states; desktop discovery, host loading, visual interpretation, and standalone installer coverage remain unverified or blocked as documented.
- Added configuration validation, network-target restrictions for visual capture, and integration/orchestration tests.

## 0.1.0 — 2026-12-11

- Initial local-first CLI and SQLite project memory.
- Saved task briefs for product, analysis, design, feature, and audit workflows.
- Added thirty skills, thirteen role definitions, platform mirrors, branding, and documentation.
