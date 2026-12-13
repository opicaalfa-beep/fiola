"""Generate platform copies of Fiola's canonical skills and specialist agents."""
from pathlib import Path
import math, struct, zlib
import json

ROOT = Path(__file__).resolve().parents[1]

SKILLS = {
"product-discovery": ("Turn an initial product idea into a grounded product brief and prioritized scope.", "Clarify the user, problem, desired outcome, platforms, constraints and success measures. Separate evidence from assumptions; ask only decision-changing questions. Compare must-have, useful-later and out-of-scope features. Produce a product brief, assumption log and acceptance criteria. Validate that each feature serves a named user need."),
"deep-research": ("Research current products, tools, services and technical choices with traceable sources.", "Translate the question into claims to verify. Prefer current primary documentation and credible evidence. Compare at least two viable choices where the decision matters. Record source, date, geography, pricing/limits, integration steps, risks and confidence. Link every time-sensitive claim; label unknowns and avoid unsupported conclusions."),
"competitor-analysis": ("Compare competitors by user outcomes and product experience.", "Define target users and jobs before selecting competitors. Inspect current public product pages and documentation. Compare core journeys, differentiators, pricing only when verified, accessibility and friction. Distinguish observed facts from inference. Deliver a feature matrix, opportunity gaps and non-copying recommendations."),
"existing-project-analysis": ("Map an existing repository before proposing or changing architecture.", "Inspect instructions, manifests, entry points, routes, tests, data access and git status. Trace one representative user flow across UI, API and storage. Cite paths and symbols. Note unknowns and risks; preserve existing conventions. Deliver architecture map, inventory and prioritized actions."),
"backend-architecture": ("Design a maintainable backend around real product requirements.", "Identify actors, workflows, data ownership, consistency and scale constraints. Choose services and persistence with explicit tradeoffs. Define boundaries, failure modes, observability and migration strategy. Map every feature to backend responsibilities. Deliver a component diagram and implementation sequence."),
"api-design": ("Specify consistent, secure API contracts that support product workflows.", "Identify consumers and operations. Define resource names, request/response schemas, validation, errors, pagination, idempotency, auth and versioning. Ensure UI needs are covered and no secret or excess data is exposed. Provide examples and contract checks."),
"database-architecture": ("Model durable data and safe schema changes.", "Convert user journeys into entities and ownership. Define keys, constraints, indexes, retention and tenant boundaries. Plan forward/backward-compatible migrations and backup assumptions. Review privacy and deletion needs. Deliver schema, relationship notes and migration checks."),
"ux-research": ("Understand users, tasks, context and friction before visual design.", "State research questions and existing evidence. Map user goals, context, accessibility needs and failure points. Use interviews, analytics or usability evidence only when actually available; do not invent observations. Separate facts and hypotheses. Deliver journey map, evidence table and open questions."),
"ux-design": ("Turn user needs into navigation, flows and complete page behavior.", "Start from user goals and UX findings. Define sitemap, entry and exit points, primary flow, alternate and error paths. Specify information hierarchy, interaction rules and loading/empty/error/success states. Include keyboard and small-screen behavior. Validate flow continuity before visual styling."),
"professional-ui-design": ("Create a distinctive, usable interface grounded in product context.", "Read the product brief and UX structure first. Define a coherent visual direction, typography, color roles, spacing and component behavior. Use the product's content and domain to guide visual choices. Check hierarchy, contrast, focus, density and responsive behavior. Avoid decorative choices without a user purpose."),
"design-system": ("Create reusable tokens and components that preserve visual consistency.", "Audit existing styles before adding new primitives. Define semantic tokens for color, typography, spacing, radius, elevation and motion. Specify component variants, states and accessibility. Map tokens to implementation names and document exceptions. Verify representative pages use the system."),
"responsive-design": ("Design and implement layouts that adapt to touch, viewport and content.", "Identify content priorities and navigation at narrow and wide sizes. Test 320/360/390/768/1024/1280/1440px where relevant. Define reflow, table strategy, touch targets, overflow and sticky behavior. Preserve key actions and information. Capture evidence for visual checks."),
"anti-generic-ai-design": ("Review UI for generic visual patterns and replace them with product-specific choices.", "Inspect the actual product domain, audience, content and brand. Flag repeated gradient/glass/card treatments, generic hero copy, meaningless decoration and inconsistent iconography only when present. Offer concrete alternatives tied to hierarchy or task completion. Keep useful patterns; do not add novelty for novelty's sake."),
"frontend-architecture": ("Structure frontend routes, state, data fetching and components for change.", "Inspect current framework and conventions. Map routes and state ownership. Define module boundaries, data/error handling, loading states, form validation and accessibility. Avoid premature abstraction. Deliver a path-level implementation plan and verify build/lint commands from project docs."),
"backend-development": ("Implement backend behavior with validation, authorization and useful failure handling.", "Trace requirements to existing patterns and API contracts. Validate all untrusted input at boundaries. Enforce authorization on the server and least privilege. Use transactions/idempotency for important writes. Add structured errors and focused tests. Run documented checks and report real outputs."),
"admin-dashboard-design": ("Design safe, efficient administrative workflows for operators.", "Identify operator roles, high-frequency tasks and risky actions. Define least-privilege views, search/filter, bulk operations, audit history and confirmation for destructive changes. Provide empty/loading/error states and responsive tables. Keep end-user and admin permissions separate."),
"rbac-permissions": ("Model roles and permissions with server-enforced least privilege.", "List actors, resources and operations. Build an explicit permission matrix. Enforce checks at every API/service boundary, including object ownership and tenant scope. Deny by default, log sensitive actions, and test allowed and forbidden cases. Avoid relying on hidden UI controls as security."),
"external-api-integration": ("Integrate external APIs with verified contracts and resilient failure handling.", "Read current vendor documentation and verify plan, region, limits and auth. Isolate credentials in environment/secret stores. Define timeouts, retries with backoff, idempotency, rate limits and safe logging. Add sandbox/contract checks where available. State which credentials and live behaviors remain unverified."),
"authentication-authorization": ("Implement authentication and authorization without leaking identity or session data.", "Use maintained standards and provider guidance. Define session/token lifecycle, recovery, MFA needs, CSRF protections and account boundaries. Enforce authorization on server actions. Store password material with approved modern hashing if self-managed. Test unauthorized and expired-session paths."),
"testing-qa": ("Verify user-visible behavior with reproducible evidence.", "Derive checks from acceptance criteria and critical journeys. Run the repository's existing test/lint/build commands first. Add focused unit, integration or browser coverage where appropriate. Include negative, edge and responsive cases. Record exact command, exit status and gaps; fix failures rather than masking them."),
"security-audit": ("Review application security and prioritize verified fixes.", "Map trust boundaries, auth, data exposure, uploads, dependencies, secrets and network calls. Use safe read-only checks first. Validate findings with reproducible evidence and severity/context. Fix in-scope defects and add regression checks. Never print secrets or claim a clean audit from a limited scan."),
"performance-optimization": ("Find and verify performance bottlenecks before optimizing.", "Measure representative workloads and identify the critical path. Inspect payloads, queries, rendering, caching and concurrency. Define a baseline and target. Make the smallest change and repeat the measurement. Check for correctness and memory tradeoffs; report device and test conditions."),
"accessibility": ("Make product flows operable and understandable for diverse users.", "Review semantic structure, keyboard navigation, focus visibility, labels, errors, contrast, zoom, motion and screen-reader announcements. Use WCAG criteria as a guide without claiming certification. Test with automated checks plus keyboard/manual review. Fix issues and record limits."),
"deployment-readiness": ("Prepare a verifiable production release plan.", "Inspect build/runtime configuration, secrets, migrations, health checks, logging, backups, rollback and environment differences. Confirm required checks and operational ownership. Never deploy or expose services without authorization. Provide PASS/FAIL/BLOCKED/NOT APPLICABLE evidence for each gate."),
"documentation": ("Write task-focused documentation that matches implemented behavior.", "Read the actual CLI, code and configuration. Explain prerequisites, install, examples, output locations and recovery. Include platform-specific commands. Link current primary references. Check commands and paths; distinguish implemented behavior from roadmap."),
"project-memory": ("Store and retrieve project decisions without keeping secrets or confusing assumptions with facts.", "Write concise, reusable facts with project scope, category, source and confidence. Scrub credentials before persistence. Search before adding to avoid duplicates. Update or supersede stale decisions explicitly. Export portable data and never describe external memory as model training."),
"feature-change-management": ("Plan and implement a feature without losing cross-layer impact.", "Trace the existing behavior and list affected user journeys, routes, APIs, data, permissions, admin and integrations. Write acceptance criteria and migration concerns. Implement in a reviewable sequence. Add focused regression checks and update docs/memory after user decisions."),
"reference-website-analysis": ("Analyze a public website reference and extract useful, original design evidence.", "Use an approved browser or search tool to inspect relevant pages. Record URL and observation date, hierarchy, navigation, interaction, responsive behavior and accessibility cues. Distinguish observed behavior from inference. Do not copy source code, protected assets or distinctive branding."),
"visual-reference-analysis": ("Translate provided screenshots or visual references into implementation guidance.", "Inspect the supplied image at its available resolution. Record layout, hierarchy, color, typography, component states and responsive clues. Mark uncertain measurements as estimates. Compare against the target product and identify which principles transfer. Do not claim hidden interactions from a still image."),
"ui-redesign-feature-parity": ("Redesign a UI while preserving required behavior and feature coverage.", "Inventory current routes, controls and permission-dependent actions. Map old-to-new locations and identify removed or changed behavior explicitly. Plan user flows and responsive states before styling. Implement with regression coverage. Confirm no required feature disappeared."),
}

AGENTS = {
"product-discovery": "Turn requests into an evidence-based product brief, users, outcomes, scope and recorded assumptions.",
"market-technology-research": "Find and compare current product, technology and service options with source/date, pricing and constraints.",
"backend-research": "Map features to data, authorization, APIs, jobs, integrations, reliability and security responsibilities.",
"ux-research": "Study user goals, context, evidence, friction and unanswered questions before styling.",
"ux-designer": "Produce sitemap, journeys, flows, page structure, states and responsive interaction details.",
"ui-designer": "Translate approved UX into a coherent product-specific visual system and component specs.",
"frontend-architect": "Own route/component/state architecture, accessibility and UI implementation quality.",
"backend-architect": "Own service boundaries, persistence, API contracts, migrations and operational quality.",
"admin-system-architect": "Design operator journeys, administration surface, auditability and role boundaries.",
"integration-agent": "Connect UI, backend and external services using explicit contracts and resilient failure handling.",
"qa-testing-agent": "Derive checks from acceptance criteria, execute them, capture exact evidence and follow failures through.",
"security-agent": "Review trust boundaries, authorization and data exposure; verify and fix concrete findings.",
"independent-reviewer": "Review the diff and evidence independently; challenge unverified completion claims and report concrete gaps.",
}

def write_skill(folder: Path, name: str, description: str, body: str):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\n# {name.replace('-', ' ').title()}\n\n## Goal\n{description}\n\n## When to use\nUse this skill when the task matches its purpose. Read project instructions and available evidence first.\n\n## Inputs\nThe user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.\n\n## Procedure\n{body}\n\n## Tools\nUse repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.\n\n## Deliverables\nSave durable artifacts in the location used by the active workflow; cite changed files and evidence.\n\n## Quality checks\nConfirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.\n\n## Avoid\nDo not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.\n", encoding="utf-8")

READ_ONLY_AGENTS={"product-discovery","market-technology-research","backend-research","ux-research","independent-reviewer","security-agent"}

def _agent_skills(name):
    return next(skills for source,(agent_id,skills) in __import__("fiola.orchestration.registry",fromlist=["ROLE_MAP"]).ROLE_MAP.items() if source==name)

def _agent_body(name, description, skills):
    tools="Read-only inspection by default. Ask the parent/host for additional access when the assigned task requires it."
    if name not in READ_ONLY_AGENTS:
        tools="Read and edit only within the assigned scope. Run commands only through the host permission controls; request approval for destructive or external actions."
    return f"""# Mission
{description}

## Responsibilities
Own the specialist outcome described above. Apply these relevant Fiola skills: {', '.join(skills)}. Inspect existing conventions and evidence before making recommendations or edits.

## Authority and boundaries
{tools}
Do not broaden scope, change unrelated files, expose secrets, or claim work performed by another agent. Never publish, deploy, spend money, or delete user data without explicit authorization from the user.

## Inputs
The user-approved assignment, repository instructions, existing implementation, relevant tests, and available MCP/project context. Label assumptions and missing evidence.

## Outputs
Return concise findings or changes with exact paths, rationale, checks actually run and their results, unresolved risks, and the next handoff. Preserve sensitive values; redact credentials in examples.

## Success criteria
- The assigned specialist outcome is complete and tied to user requirements.
- Existing project behavior and ownership boundaries are respected.
- Evidence supports every factual conclusion and verification claim.
- The next specialist can continue from the handoff without guessing.
"""

def agents_doc(name, description, skills, platform="canonical"):
    body=_agent_body(name,description,skills)
    quoted=json.dumps(description,ensure_ascii=False)
    if platform=="antigravity":
        allowed=["read_file"]
        if name not in READ_ONLY_AGENTS:allowed += ["edit_file","write_file","run_command"]
        front=f"---\nname: {name}\ndescription: {quoted}\ntools:\n"+"".join(f"  - {tool}\n" for tool in allowed)+f"subagent: true\nmainAgent: false\nmodel: inherit\ncommandExecutionPolicy: sandbox\nskills:\n"+"".join(f"  - skills/{skill}\n" for skill in skills)+"---\n"
    elif platform=="claude":
        tools="Read, Grep, Glob" if name in READ_ONLY_AGENTS else "Read, Grep, Glob, Edit, Write, Bash"
        mode="plan" if name in READ_ONLY_AGENTS else "default"
        front=f"---\nname: {name}\ndescription: {quoted}\ntools: {tools}\npermissionMode: {mode}\nskills:\n"+"".join(f"  - {skill}\n" for skill in skills)+"---\n"
    else:
        front=f"---\nname: {name}\ndescription: {quoted}\n---\n"
    return front+"\n"+body

def rgb_png(path: Path, size=256):
    px = [[(0,0,0,0) for _ in range(size)] for _ in range(size)]
    def circle(cx, cy, r, col):
        for y in range(max(0,cy-r), min(size,cy+r+1)):
            for x in range(max(0,cx-r), min(size,cx+r+1)):
                if (x-cx)**2+(y-cy)**2 <= r*r: px[y][x]=col
    def line(x0,y0,x1,y1,r,col):
        steps=max(abs(x1-x0),abs(y1-y0),1)
        for i in range(steps+1):
            x=round(x0+(x1-x0)*i/steps); y=round(y0+(y1-y0)*i/steps); circle(x,y,r,col)
    ink=(29,49,73,255); teal=(31,158,147,255); amber=(231,157,71,255); blue=(80,130,174,255)
    nodes=[(128,54,teal),(62,130,blue),(194,130,amber),(128,202,teal)]
    for (x,y,_) in nodes: line(128,128,x,y,8,ink)
    circle(128,128,23,ink)
    for x,y,c in nodes: circle(x,y,19,c); circle(x,y,7,(255,255,255,255))
    raw=b"".join(b"\0"+b"".join(bytes(c) for c in row) for row in px)
    def chunk(tag,data): return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",size,size,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(raw,9))+chunk(b"IEND",b""))

def main():
    canonical=ROOT/"skills"
    for name,(description,body) in SKILLS.items(): write_skill(canonical/name,name,description,body)
    for mirror in [ROOT/".agents"/"skills",ROOT/".codex"/"skills",ROOT/".claude"/"skills"]:
        for name in SKILLS:
            dest=mirror/name; dest.mkdir(parents=True,exist_ok=True)
            (dest/"SKILL.md").write_bytes((canonical/name/"SKILL.md").read_bytes())
    for name,description in AGENTS.items():
        skills=_agent_skills(name)
        data=agents_doc(name,description,skills)
        (ROOT/"agents"/f"{name}.md").parent.mkdir(parents=True,exist_ok=True)
        (ROOT/"agents"/f"{name}.md").write_text(data,encoding="utf-8")
        antigravity=agents_doc(name,description,skills,"antigravity")
        claude=agents_doc(name,description,skills,"claude")
        for platform,content in [(ROOT/".agents"/"agents",antigravity),(ROOT/".claude"/"agents",claude)]:
            (platform/f"{name}.md").parent.mkdir(parents=True,exist_ok=True)
            (platform/f"{name}.md").write_text(content,encoding="utf-8")
        agent_id = next(agent_id for source,(agent_id,_) in __import__("fiola.orchestration.registry",fromlist=["ROLE_MAP"]).ROLE_MAP.items() if source==name)
        codex_file=ROOT/".codex"/"agents"/f"{agent_id}.toml"
        codex_file.parent.mkdir(parents=True,exist_ok=True)
        # JSON basic strings are valid TOML strings and safely escape embedded newlines/quotes.
        codex_body=_agent_body(name,description,skills)
        codex_file.write_text(f"name = {json.dumps(agent_id)}\ndescription = {json.dumps(description)}\ndeveloper_instructions = {json.dumps(codex_body)}\n",encoding="utf-8")
        package_agents=ROOT/"fiola"/"data"/"agents"
        package_agents.mkdir(parents=True,exist_ok=True)
        (package_agents/f"{name}.md").write_text(data,encoding="utf-8")
        package_claude=ROOT/"fiola"/"data"/"claude-agents"
        package_claude.mkdir(parents=True,exist_ok=True)
        (package_claude/f"{name}.md").write_text(claude,encoding="utf-8")
        package_antigravity=ROOT/"fiola"/"data"/"antigravity-agents"
        package_antigravity.mkdir(parents=True,exist_ok=True)
        (package_antigravity/f"{name}.md").write_text(antigravity,encoding="utf-8")
        package_codex=ROOT/"fiola"/"data"/"codex-agents"
        package_codex.mkdir(parents=True,exist_ok=True)
        (package_codex/f"{agent_id}.toml").write_bytes(codex_file.read_bytes())
    packaged=ROOT/"fiola"/"data"/"skills"
    for name in SKILLS:
        dest=packaged/name; dest.mkdir(parents=True,exist_ok=True)
        (dest/"SKILL.md").write_bytes((canonical/name/"SKILL.md").read_bytes())
    assets=ROOT/"assets"; assets.mkdir(exist_ok=True)
    (assets/"logo-light.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 560 160"><g fill="none" stroke="#1d3149" stroke-width="9" stroke-linecap="round"><path d="M84 80 48 38M84 80l36-42M84 80l-36 42M84 80l36 42"/></g><g><circle cx="84" cy="80" r="18" fill="#1d3149"/><circle cx="48" cy="38" r="13" fill="#1f9e93"/><circle cx="120" cy="38" r="13" fill="#5090ae"/><circle cx="48" cy="122" r="13" fill="#e79d47"/><circle cx="120" cy="122" r="13" fill="#1f9e93"/><circle cx="84" cy="80" r="5" fill="#fff"/></g><text x="165" y="105" font-family="Inter,Arial,sans-serif" font-weight="650" font-size="76" letter-spacing="-3" fill="#1d3149">fiola</text></svg>\n''',encoding="utf-8")
    (assets/"logo-dark.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 560 160"><g fill="none" stroke="#eaf1f6" stroke-width="9" stroke-linecap="round"><path d="M84 80 48 38M84 80l36-42M84 80l-36 42M84 80l36 42"/></g><g><circle cx="84" cy="80" r="18" fill="#eaf1f6"/><circle cx="48" cy="38" r="13" fill="#54c8b4"/><circle cx="120" cy="38" r="13" fill="#80bce0"/><circle cx="48" cy="122" r="13" fill="#f0b05e"/><circle cx="120" cy="122" r="13" fill="#54c8b4"/><circle cx="84" cy="80" r="5" fill="#1d3149"/></g><text x="165" y="105" font-family="Inter,Arial,sans-serif" font-weight="650" font-size="76" letter-spacing="-3" fill="#eaf1f6">fiola</text></svg>\n''',encoding="utf-8")
    (assets/"favicon.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><g fill="none" stroke="#1d3149" stroke-width="18" stroke-linecap="round"><path d="M128 128 62 54M128 128 194 54M128 128 62 202M128 128l66 74"/></g><circle cx="128" cy="128" r="28" fill="#1d3149"/><circle cx="62" cy="54" r="21" fill="#1f9e93"/><circle cx="194" cy="54" r="21" fill="#5090ae"/><circle cx="62" cy="202" r="21" fill="#e79d47"/><circle cx="194" cy="202" r="21" fill="#1f9e93"/></svg>\n''',encoding="utf-8")
    rgb_png(assets/"fiola-mark.png")
    print(f"Generated {len(SKILLS)} skills, {len(AGENTS)} agents, package/platform mirrors and logo assets.")

if __name__=="__main__": main()
