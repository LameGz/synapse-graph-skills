---
id: rec_paths
title: Portable host rules
status: active
created: 2026-12-12
updated: 2026-12-12
evidence:
  - tests/test_distribution.py
applies_to:
  - adapters/install_adapter.py
  - adapters/hosts/
verified_by:
  - host_paths
  - unpacked
---

## Rule

Keep user-authored instructions intact and resolve the project from the checkout where the command runs.

## Why

Absolute project paths can target another working copy. Several systems expose aliases for their temporary directory.

## Verify

Run the host matrix with aliases, UTF-8 and spaces. Confirm no instructions point back to the source project.
