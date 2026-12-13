"""Loads the canonical role catalog and reports which native runners exist."""
from __future__ import annotations

import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

ROLE_MAP = {
    "product-discovery": ("fiola_product_researcher", ["product-discovery", "deep-research"]),
    "market-technology-research": ("fiola_market_researcher", ["deep-research", "competitor-analysis"]),
    "backend-research": ("fiola_backend_researcher", ["backend-architecture", "database-architecture", "api-design"]),
    "ux-research": ("fiola_ux_researcher", ["ux-research", "competitor-analysis"]),
    "ux-designer": ("fiola_ux_designer", ["ux-design", "responsive-design"]),
    "ui-designer": ("fiola_ui_designer", ["professional-ui-design", "design-system", "anti-generic-ai-design"]),
    "frontend-architect": ("fiola_frontend_architect", ["frontend-architecture", "accessibility", "responsive-design"]),
    "backend-architect": ("fiola_backend_architect", ["backend-architecture", "api-design", "database-architecture"]),
    "admin-system-architect": ("fiola_admin_architect", ["admin-dashboard-design", "rbac-permissions"]),
    "integration-agent": ("fiola_integration_engineer", ["external-api-integration", "authentication-authorization"]),
    "qa-testing-agent": ("fiola_qa_engineer", ["testing-qa", "accessibility"]),
    "security-agent": ("fiola_security_reviewer", ["security-audit", "authentication-authorization"]),
    "independent-reviewer": ("fiola_independent_reviewer", ["existing-project-analysis", "testing-qa", "security-audit"]),
}


@dataclass(frozen=True)
class AgentSpec:
    id: str
    source: str
    name: str
    description: str
    instructions: str
    skills: tuple[str, ...]


def catalog_paths() -> tuple[Path, Path]:
    source_root = Path(__file__).resolve().parents[2]
    role_root = source_root / "agents"
    if not role_root.exists():
        role_root = Path(__file__).resolve().parent.parent / "data" / "agents"
    return role_root, source_root / "skills"


def load_agents() -> list[AgentSpec]:
    role_root, _ = catalog_paths()
    agents = []
    for filename, (agent_id, skills) in ROLE_MAP.items():
        path = role_root / f"{filename}.md"
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8")
        parts = raw.split("---", 2)
        body = parts[2].strip() if len(parts) == 3 else raw
        lines = parts[1].splitlines() if len(parts) == 3 else []
        description = next((line.split(":", 1)[1].strip() for line in lines if line.startswith("description:")), filename.replace("-", " "))
        agents.append(AgentSpec(agent_id, filename, filename.replace("-", " ").title(), description, body, tuple(skills)))
    return agents


def get_agent(agent_id: str) -> AgentSpec:
    for agent in load_agents():
        if agent.id == agent_id or agent.source == agent_id:
            return agent
    raise ValueError(f"Unknown Fiola agent: {agent_id}")


def runners() -> dict[str, dict[str, str | bool]]:
    found = {}
    for name, command in [("codex", "codex"), ("claude", "claude"), ("antigravity", "agy")]:
        path = shutil.which(command)
        found[name] = {"installed": path is not None, "command": path or command,
                       "execution": path is not None,
                       "note": "Official CLI runner" if path else "NOT_INSTALLED"}
    return found
