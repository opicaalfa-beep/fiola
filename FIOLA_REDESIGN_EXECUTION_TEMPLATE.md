# Fiola project redesign brief

Copy this prompt into Codex Desktop after opening and connecting the target project. Replace the bracketed values. Do not include credentials or secrets.

```text
You are coordinating a complete redesign and implementation using the Fiola tools and agents available in this open workspace.

## Project goal
- Product/project: [name and short description]
- Audience and primary user need: [audience, problem and desired outcome]
- Desired result: [specific improvements]
- Current workspace root must be: [expected project path; verify with project_analyze]

## References and direction
- Reference images: [attached images and/or workspace-relative paths, preferably under design-references/]
- Priority of reference colors: [high / medium / low]
- Priority of overall reference direction: [high / medium / low]
- What to learn from each reference: [layout, hierarchy, typography, spacing, components, mood]
- What must remain distinct: [choices from references that must not be blended]
- Originality constraints: [do not copy marks, branded assets or exact compositions]

## Technical requirements
- Required or preferred stack: [stack, or “inspect and recommend”]
- Pages/routes to redesign or add: [list, or ask Fiola to discover existing pages]
- Existing API/backend/database/authentication contracts to preserve: [list]
- Required user flows: [create/read/update/delete, search, filters, permissions, etc.]
- Existing behavior that must not regress: [list]
- New backend behavior allowed: [none / specific permitted changes]

## Change scope and safety
- Scope: [frontend-only / frontend with backend / admin-only / full redesign / migration]
- Allowed write paths: [explicit project-relative paths]
- Protected paths that must remain unchanged: [backend, migrations, auth, config, etc.]
- Dependencies/services: [allowed and prohibited services, fonts, APIs, paid products]
- Sandbox/approval constraints: keep the current host policy; do not use --yolo or weaken permissions.

## Quality and acceptance
- Responsive sizes: [at minimum mobile, tablet, desktop; name pixel widths]
- Required states: [loading, empty, error/retry, success, permission denied, etc.]
- Tests: [project test commands and required CRUD/validation/persistence cases]
- Browser checks: [navigation, forms, keyboard, touch, responsive layout]
- Visual review: capture screenshots and send the actual images to an image-capable reviewer; keep automated metrics separate from image observations.
- Acceptance conditions: [measurable conditions]

## Execution instructions
1. Verify the current project root before reading or writing. Stop if it is not the path above.
2. Discover project pages, relevant APIs, authentication and existing behavior from source. Distinguish observations from assumptions.
3. Discover reference images, hand off the selected image bytes, inspect each image, and record per-image observations plus synthesis and explicit priorities. If image analysis is unavailable, report BLOCKED.
4. Create a concise plan covering files, API contract, UX flows, design decisions, architecture and tests.
5. Use focused registered Fiola agents for independent read-only analysis. Run at most two researchers in parallel; they must not write.
6. Use one registered writer at a time. For a restricted scope, use Fiola's scoped execution with the declared allowed paths. Do not edit protected paths.
7. Run real tests and start the application locally when possible. Test the implemented interactions against the existing backend.
8. Capture responsive screenshots, run automated layout checks, and request an independent image-based review. Do not call CSS inspection visual review.
9. Use an independent read-only reviewer for code/API/security/maintainability. If it finds a concrete defect, send it to one writer, then rerun affected checks.
10. Report exact commands, agent IDs, run IDs, statuses, changed paths, test results, screenshot paths, hashes, errors and blocked items. Never treat an exit code or created file alone as proof of success.

Do not modify a different project, global Codex configuration, or any path outside the allowed scope. Do not create a new CLI or MCP service if an existing Fiola tool supports the task. Keep the final code maintainable for a human developer.
```
