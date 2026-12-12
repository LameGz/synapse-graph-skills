---
id: rec_distribution
title: Reproducible distribution
status: active
created: 2026-12-12
updated: 2026-12-12
evidence:
  - scripts/build_dist.py
applies_to:
  - synapse-graph-memory/scripts/
  - synapse-graph-memory/examples/
  - synapse-graph-memory/SKILL.md
  - scripts/build_dist.py
  - adapters/
  - synapse-graph-memory.skill
  - .github/workflows/release.yml
verified_by:
  - archive
  - unpacked
---

## Rule

Distribute the same skill runtime and installer that the source checkout tests.

## Why

The archive is a committed deliverable and can drift independently from source code.

## Verify

Run the byte check and isolated rebuild. Invoke the CLI from an unpacked archive.
