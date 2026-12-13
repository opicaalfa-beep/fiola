# Agents

Fiola retains 13 specialist definitions and 30 skills. Native agents contain a mission, responsibilities, authority boundaries, inputs, outputs, and success criteria; platform formats add each host's supported tool/permission controls. `fiola agents list` shows IDs and `fiola agents get <id>` displays a definition. `fiola connect <platform> --agents <id...>` selects catalog files; omitted selection installs all. `fiola team run` invokes installed CLIs, not Python stand-ins. Parallel runs are read-only; write mode requires one explicit agent. Host-level permissions remain authoritative.

The platform-generated files are versioned from `scripts/build_catalog.py`. See [orchestration limits](agent-orchestration.md) and [platform audit](audits/fiola-2.1-platform-audit.md).
