---
name: database-architecture
description: Model durable data and safe schema changes.
---

# Database Architecture

## Goal
Model durable data and safe schema changes.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Convert user journeys into entities and ownership. Define keys, constraints, indexes, retention and tenant boundaries. Plan forward/backward-compatible migrations and backup assumptions. Review privacy and deletion needs. Deliver schema, relationship notes and migration checks.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
