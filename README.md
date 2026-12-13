<p align="center"><img src="assets/fiola-mark.png" width="300" alt="Fiola"></p>

<h1 align="center">A practical engineering workspace for AI coding agents</h1>

<p align="center">
  <strong>Understand the codebase. Bring the right expertise. Make bounded changes. Keep the evidence.</strong>
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="30 specialist skills" src="https://img.shields.io/badge/Skills-30-6C5CE7">
  <img alt="13 specialist agents" src="https://img.shields.io/badge/Agents-13-167D8D">
  <img alt="Local first" src="https://img.shields.io/badge/Local--first-yes-238636">
  <img alt="Alpha" src="https://img.shields.io/badge/Status-alpha-orange">
</p>

**Fiola is a local-first, open-source workbench that helps Codex, Claude Code, and Antigravity work on real software projects with a clearer process.** It brings codebase analysis, task-specific expertise, specialist agent roles, project memory, workflow records, and optional browser checks into one Python CLI and local MCP server.

Fiola is the coordinator around your coding tools: it uses their installed command-line interfaces, sign-in, and model configuration. It does not provide a model of its own or claim that a suggested check, agent response, detected app, or screenshot metric proves the product is correct.

## Fiola in one picture

<p align="center"><img src="assets/fiola-workflow.svg" width="900" alt="Fiola maps a project and task to relevant skills and specialist agents, invokes an installed coding host, then saves results for review and verification"></p>

## What Fiola can help with

Fiola organizes work across a project's lifecycle:

- **Understand an existing project:** inventory files, languages, manifests, repository guidance, architecture clues, API declarations, design files, and quality-check candidates.
- **Shape new work:** capture a product brief, assumptions, research, workflows, and a scoped implementation plan.
- **Improve a product:** analyze a codebase, plan features, backend or frontend work, redesigns, reference sites, and quality or security audits.
- **Coordinate specialist sessions:** choose from 13 role definitions and run installed Codex, Claude Code, or Antigravity CLI sessions. Research can run in parallel; shared-project writes are limited to one selected agent.
- **Keep project context:** save workflows, decisions, memory, and run artifacts in the project's `.fiola/` directory; keep personal preferences in global memory when selected.
- **Check responsive pages:** optionally use Playwright to capture browser metrics and screenshots at several viewport sizes. Image-based interpretation is a separate handoff to a vision-capable host.

### What does Fiola analyze?

Fiola's local project inventory examines repository structure, source and configuration files, manifests, guidance files, Git status, and recognizable routes, APIs, stylesheets, and quality-check candidates. These are **source-derived clues**, not proof of deployed behavior or a complete semantic understanding of the application.

For visual work, Fiola can capture page layout metrics and screenshots. Automated checks can flag issues such as overflow, overlapping visible controls, missing accessible names, broken images, console errors, and failed requests. A separate image-review step can send explicitly selected screenshots to a vision-capable host. Automated metrics and image-based observations are reported separately.

## 30 built-in skills

Skills are focused, reusable procedures. Fiola selects relevant skills for a task and specialist role; it does not need to load every skill into every session.

| Area | Skills |
|---|---|
| Product and research | Product discovery, UX research, competitor analysis, deep research |
| UX and visual design | UX design, professional UI design, design systems, accessibility, responsive design, anti-generic AI design, reference website analysis, visual reference analysis, feature-parity redesign |
| Software engineering | Existing-project analysis, frontend architecture, backend architecture, backend development, API design, database architecture, external API integration, feature change management, performance optimization |
| Quality and operations | Testing and QA, security audit, authentication and authorization, RBAC and permissions, deployment readiness, documentation, project memory, admin dashboard design |

The **13 specialist roles** include product and UX researchers, UX and UI designers, frontend and backend architects, backend researcher, integration engineer, QA engineer, security reviewer, market researcher, admin architect, and independent reviewer.

Inspect the installed catalog with `fiola skills list` and `fiola agents list`.

## How it works

1. **Connect a project and host.** Fiola discovers supported local tools and prepares native skill, agent, and MCP files for Codex, Claude Code, or Antigravity.
2. **Describe the outcome.** Start a workflow or ask Fiola to analyze, design, research, build, or audit a project.
3. **Gather bounded context.** Fiola inventories the workspace and picks task-relevant skills and roles. Candidate checks are discovered, not run automatically.
4. **Run the selected host.** Managed sessions invoke the installed provider CLI under its configured sign-in and permission controls. Research sessions may run in parallel; a managed write run uses one selected agent. Restricted writes can use disposable copies and explicit path allowlists.
5. **Review the record.** Fiola stores plans, run status, agent outputs, and verification evidence in `.fiola/runs/`. Failed, blocked, or incomplete work keeps that status rather than being reported as done.

Fiola's local stdio MCP server exposes project, workflow, memory, skill, agent, design, quality-discovery, security-candidate, and visual-check tools to connected hosts. It does not open a public network server.

## Quick start

**Requirements:** Python 3.10 or newer. Install and authenticate at least one supported coding host separately to run managed agent sessions.

### Windows PowerShell

```powershell
py -3 -m pip install .
fiola setup
```

### macOS / Linux

```bash
python3 -m pip install .
fiola setup
```

Setup begins with discovery and a dry run. Choose a scope and platform, inspect the planned changes, then apply with `--install`. A direct `fiola connect` requires `--yes`. Existing conflicting user files are preserved. Restart the host if needed, then verify that its own UI actually loads Fiola.

If the command is not on `PATH`, run `py -3 -m fiola.cli` on Windows or `python3 -m fiola.cli` on macOS/Linux. For development, use `python -m pip install -e .`.

See the focused guides for [Windows](docs/windows-installation.md), [macOS](docs/macos-installation.md), [Linux](docs/linux-installation.md), and [troubleshooting](docs/troubleshooting.md).

## Try a workflow

Run these from the project you want Fiola to work on:

```powershell
# Check available local hosts and capabilities
fiola integrations

# Inspect the project and create a plan
fiola analyze "Map the architecture, main risks, and useful next steps"
fiola team plan "Add team invitations and role-based access" --mode feature

# Run a read-only specialist review using an installed provider
fiola team run "Review architecture and risks" --mode audit --provider codex

# Run one selected agent with write access, subject to host permissions
fiola team run "Implement the selected API endpoint" --agents fiola_backend_architect --write --provider codex

# Review saved run records
fiola status
```

Change `codex` to `claude` or `antigravity` when that provider's supported CLI is installed and authenticated. See [orchestration and limits](docs/agent-orchestration.md).

## Optional responsive browser checks

```powershell
python -m pip install -e ".[visual]"
playwright install chromium
fiola visual capture http://127.0.0.1:3000
```

The capture follows same-origin links up to the configured page limit and records responsive layout and browser diagnostics. It inventories forms and buttons without submitting or activating them. Remote URLs require `--allow-remote`; private and reserved addresses are blocked. See [visual testing](docs/visual-testing.md).

## Local memory

```powershell
fiola memory add "Use PostgreSQL for relational reporting" --category architecture
fiola memory search "PostgreSQL"
fiola memory --scope global add "Prefer concise Arabic setup guidance" --category preferences
```

Project memory and workflow data live under `.fiola/`; global preferences live under the user's home `.fiola/`. Memory search uses local text retrieval with lightweight relevance ordering, not embeddings. Updates retain prior versions. Credential scrubbing is best-effort: never store keys or passwords.

## Project layout

- `fiola/` — Python CLI, orchestration, integrations, MCP server, memory, and optional visual checks.
- `skills/` and `agents/` — canonical editable skill and role catalogs.
- `fiola/data/` — packaged host-ready catalogs.
- `assets/` — Fiola logos, icon, and README workflow illustration.
- `.fiola/` — ignored local project state, memory, and run reports.
- `docs/` — installation, host integration, architecture, security, troubleshooting, and acceptance guides.

After changing canonical catalogs, run `python scripts/build_catalog.py` to refresh generated mirrors.

## Platform support and honest status

Fiola is an **alpha CLI and Python library**. Codex, Claude Code, and Antigravity can be prepared for native integration, and managed sessions can invoke their installed CLIs when available. Desktop detection or written configuration alone does not prove that a host loaded Fiola. Desktop UI loading and each provider's runtime behavior need verification in their target applications. There is no standalone OS installer or automatic updater.

Fiola runs orchestration and lightweight project analysis locally. The selected host controls model access and may process task context according to its own service and privacy terms. Read [security](SECURITY.md), the [platform audit](docs/audits/fiola-2.1-platform-audit.md), and [architecture and research](docs/research-and-architecture.md) before use in sensitive projects.

### ملخص بالعربية

**فيولا (Fiola)** أداة محلية مفتوحة المصدر لتنظيم العمل الهندسي مع وكلاء البرمجة مثل Codex وClaude Code وAntigravity. تفحص بنية المشروع وملفاته وإعداداته لاستخراج مؤشرات تساعد على فهمه، ثم تختار المهارات والخبرات المناسبة للمهمة وتنسّق جلسات الأدوات المثبتة على جهازك. تحفظ الخطط والنتائج والذاكرة محليًا، وتوفر فحوصًا اختيارية لتجاوب صفحات الويب. تضم حاليًا **30 مهارة متخصصة و13 دورًا لوكلاء**. مؤشرات التحليل ليست إثباتًا كاملًا لسلوك التطبيق، كما أن دعم الواجهات المكتبية يحتاج تحققًا داخل التطبيق نفسه.

## Contributing and verification

```powershell
python scripts/build_catalog.py
python -m unittest discover -s tests -v
python -m fiola.cli doctor
```

Read [contributing](CONTRIBUTING.md) and [the changelog](CHANGELOG.md). Version 2.1.2.
