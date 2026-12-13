---
name: security-audit
description: Review application security and prioritize verified fixes.
---

# Security Audit

## Goal
Review application security and prioritize verified fixes.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Map trust boundaries, auth, data exposure, uploads, dependencies, secrets and network calls. Use safe read-only checks first. Validate findings with reproducible evidence and severity/context. Fix in-scope defects and add regression checks. Never print secrets or claim a clean audit from a limited scan.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
