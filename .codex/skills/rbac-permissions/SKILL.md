---
name: rbac-permissions
description: Model roles and permissions with server-enforced least privilege.
---

# Rbac Permissions

## Goal
Model roles and permissions with server-enforced least privilege.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
List actors, resources and operations. Build an explicit permission matrix. Enforce checks at every API/service boundary, including object ownership and tenant scope. Deny by default, log sensitive actions, and test allowed and forbidden cases. Avoid relying on hidden UI controls as security.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
