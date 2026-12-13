---
name: existing-project-analysis
description: Map an existing repository before proposing or changing architecture.
---

# Existing Project Analysis

## Goal
Map an existing repository before proposing or changing architecture.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Inspect instructions, manifests, entry points, routes, tests, data access and git status. Trace one representative user flow across UI, API and storage. Cite paths and symbols. Note unknowns and risks; preserve existing conventions. Deliver architecture map, inventory and prioritized actions.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
