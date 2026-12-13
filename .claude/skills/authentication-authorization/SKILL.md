---
name: authentication-authorization
description: Implement authentication and authorization without leaking identity or session data.
---

# Authentication Authorization

## Goal
Implement authentication and authorization without leaking identity or session data.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Use maintained standards and provider guidance. Define session/token lifecycle, recovery, MFA needs, CSRF protections and account boundaries. Enforce authorization on server actions. Store password material with approved modern hashing if self-managed. Test unauthorized and expired-session paths.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
