---
name: testing-qa
description: Verify user-visible behavior with reproducible evidence.
---

# Testing Qa

## Goal
Verify user-visible behavior with reproducible evidence.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Derive checks from acceptance criteria and critical journeys. Run the repository's existing test/lint/build commands first. Add focused unit, integration or browser coverage where appropriate. Include negative, edge and responsive cases. Record exact command, exit status and gaps; fix failures rather than masking them.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
