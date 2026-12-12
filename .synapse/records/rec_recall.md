---
id: rec_recall
title: Decisions and supersession
status: active
created: 2026-12-12
updated: 2026-12-12
evidence:
  - tests/test_recall.py
applies_to:
  - synapse-graph-memory/scripts/recall.py
  - synapse-graph-memory/scripts/store.py
  - synapse-graph-memory/scripts/model.py
  - synapse-graph-memory/scripts/impact.py
verified_by:
  - expiry
  - scope
---

## Rule

Resolve the published terminal before reporting a rule. An expired terminal cannot revive earlier decisions.

## Why

An obsolete instruction can still have a stronger lexical match.

## Verify

Check the inclusive date boundary, an expired successor and two symbols in one file.
