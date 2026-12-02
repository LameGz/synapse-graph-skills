# Redelivery decisions

## Exponential backoff

Delay transient connector failures by one minute and then double the delay.

## Queue handoff

Enqueue failed deliveries once. A durable worker owns subsequent attempts.
