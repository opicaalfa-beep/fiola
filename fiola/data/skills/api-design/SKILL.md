---
name: api-design
description: Specify consistent, secure API contracts that support product workflows.
---

# Api Design

## Goal
Specify consistent, secure API contracts that support product workflows.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Identify consumers and operations. Define resource names, request/response schemas, validation, errors, pagination, idempotency, auth and versioning. Ensure UI needs are covered and no secret or excess data is exposed. Provide examples and contract checks.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
