# Fiola shared operating rules

This file is the canonical short rule set for Codex, Claude Code, Antigravity, and other coding agents.

## Operating principles
- Understand the user's outcome and inspect the repository before making changes.
- Read the matching Fiola specialist skill(s) from `skills/` or the platform mirror. Skills are procedures, not proof that work was completed.
- Separate observations, assumptions, and recommendations. Use current primary sources for changing technical claims.
- For substantial work, leave a durable brief and progress evidence under `.fiola/runs/<run-id>/`.
- Implement the authorized task. Do not stop at a report when the request calls for code.
- Preserve existing behavior and project conventions. Make changes reviewable and scoped.
- Run the project's documented, relevant verification. Record the actual command and result; never invent a pass.
- Do not place secrets in code, reports, logs, memory, or version control. Ask before external publication, destructive data operations, or financial actions.
- Use specialist agents only when the active host supplies real delegation tools. Otherwise perform focused role passes sequentially and label them as reviews, not separate agents.
- End with changed files, verified behavior, commands/results, limitations, and the next required user action.

## Shared source of truth
- `skills/` is canonical. `.agents/skills/`, `.codex/skills/`, and `.claude/skills/` are generated mirrors. Update `skills/` then run `python scripts/build_catalog.py`.
- `agents/` is the canonical role catalog. Platform-specific agent files are generated mirrors.
- `fiola/` contains the local CLI and memory/workflow engine. `.fiola/` stores per-project local state and is gitignored.
- Platform instruction files should point back here; avoid duplicating conflicting rules.
