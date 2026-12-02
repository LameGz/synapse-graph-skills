---
id: rec_rounding
title: Refund precision
status: active
created: 2026-06-01
updated: 2026-06-01
evidence:
  - src/payment/refund.ts
applies_to:
  - src/payment/refund.ts
tags:
  - refundAmount
---

## Rule

Round once after summing refund lines.

## Why

Per-line rounding drifts from the total.

## Verify

Compare three fractional lines with the expected total.
