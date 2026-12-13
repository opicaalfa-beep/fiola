---
name: deployment-readiness
description: Prepare a verifiable production release plan.
---

# Deployment Readiness

## Goal
Prepare a verifiable production release plan.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Inspect build/runtime configuration, secrets, migrations, health checks, logging, backups, rollback and environment differences. Confirm required checks and operational ownership. Never deploy or expose services without authorization. Provide PASS/FAIL/BLOCKED/NOT APPLICABLE evidence for each gate.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
