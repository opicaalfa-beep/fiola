---
name: performance-optimization
description: Find and verify performance bottlenecks before optimizing.
---

# Performance Optimization

## Goal
Find and verify performance bottlenecks before optimizing.

## When to use
Use this skill when the task matches its purpose. Read project instructions and available evidence first.

## Inputs
The user request, repository context, relevant files and constraints. Ask only for missing information that changes a material decision.

## Procedure
Measure representative workloads and identify the critical path. Inspect payloads, queries, rendering, caching and concurrency. Define a baseline and target. Make the smallest change and repeat the measurement. Check for correctness and memory tradeoffs; report device and test conditions.

## Tools
Use repository-native tools and current official documentation. Do not install or run untrusted tools without inspection.

## Deliverables
Save durable artifacts in the location used by the active workflow; cite changed files and evidence.

## Quality checks
Confirm the output answers the request, preserves existing behavior, distinguishes fact from assumption, and includes reproducible verification.

## Avoid
Do not invent requirements, external research, successful checks, or visual observations. Do not expose secrets.
