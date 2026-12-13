---
name: project-memory
description: Store and retrieve project decisions without keeping secrets or confusing assumptions with facts.
---

# Project Memory

## Goal
Store and retrieve project decisions without keeping secrets or confusing assumptions with facts.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Write concise, reusable facts with project scope, category, source and confidence. Scrub credentials before persistence. Search before adding to avoid duplicates. Update or supersede stale decisions explicitly. Export portable data and never describe external memory as model training.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
