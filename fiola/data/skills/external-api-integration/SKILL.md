---
name: external-api-integration
description: Integrate external APIs with verified contracts and resilient failure handling.
---

# External Api Integration

## Goal
Integrate external APIs with verified contracts and resilient failure handling.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Read current vendor documentation and verify plan, region, limits and auth. Isolate credentials in environment/secret stores. Define timeouts, retries with backoff, idempotency, rate limits and safe logging. Add sandbox/contract checks where available. State which credentials and live behaviors remain unverified.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
