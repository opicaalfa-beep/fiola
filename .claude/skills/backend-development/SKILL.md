---
name: backend-development
description: Implement backend behavior with validation, authorization and useful failure handling.
---

# Backend Development

## Goal
Implement backend behavior with validation, authorization and useful failure handling.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Trace requirements to existing patterns and API contracts. Validate all untrusted input at boundaries. Enforce authorization on the server and least privilege. Use transactions/idempotency for important writes. Add structured errors and focused tests. Run documented checks and report real outputs.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
