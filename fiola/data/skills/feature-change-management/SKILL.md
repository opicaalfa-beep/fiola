---
name: feature-change-management
description: Plan and implement a feature without losing cross-layer impact.
---

# Feature Change Management

## Goal
Plan and implement a feature without losing cross-layer impact.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Trace the existing behavior and list affected user journeys, routes, APIs, data, permissions, admin and integrations. Write acceptance criteria and migration concerns. Implement in a reviewable sequence. Add focused regression checks and update docs/memory after user decisions.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
