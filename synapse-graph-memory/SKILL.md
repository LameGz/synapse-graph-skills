---
name: synapse-graph-memory
description: Recall current repository decisions by file, symbol, or topic and explicitly record approved decisions with evidence.
---

# Synapse Graph Memory

Use this skill before working on code that may be governed by a repository
decision. The runtime requires Python 3.10 or later. Substitute the installed
path to `scripts/synapse.py` and the actual project path in the commands.

## Recall before changing code

```text
python "<skill>/scripts/synapse.py" --project "<project>" recall --paths "src/payment/refund.ts" --query "refund"
```

Give `--paths`, `--query`, or both. Paths are relative to the target project.
Use a complete symbol such as `config:REFUND_RETRY_MAX` in the query when a
decision may apply to that symbol.

- An empty response means no decision fit the query and byte budget.
- For each current decision, follow `rule` and consult `evidence` as needed.
- `redirected_from` identifies older records that led to a current decision.
- An `expired_notice` calls for review. A prior rule in the chain stays retired.
- The default limit is three lines and the default `--budget-tokens` is 450
  serialized UTF-8 bytes, including the JSON Lines delimiters.

## Record an approved decision

Write only when explicitly asked. Use a stable `rec_<slug>` ID and repository
evidence. Include what to do, why, and how to verify it. For a decision already
written in an ADR, cite its exact, unique Markdown heading.

```text
python "<skill>/scripts/synapse.py" --project "<project>" remember --id rec_day_cut --title "Settlement cutoff" --from-doc "docs/day-cut.md#Daily sealing" --applies-to "src/payment/refund*"
```

Use `--json -` for an object from stdin or `--json <file>` for an object on disk.
The object takes `id`, `title`, `rule`, `why`, `verify`, `evidence`,
`applies_to`, `supersedes`, `tags`, `status`, `valid_until`, and
`from_doc`. The four list fields take arrays of strings. In field mode, repeat
the corresponding flag for each value.

- Record Markdown lives in `.synapse/records/<id>.md`. Commit decision files
  alongside code or ADR changes.
- Use `--replace` to edit an existing record. To publish a successor, use a new
  ID and repeat `--supersedes <old_id>` for every predecessor it replaces.
- `draft`, `active`, and `expired` are the stored statuses. A draft can propose
  a successor. Once published, a successor retires its predecessors even after
  its own expiry. A decision stays valid on its `valid_until` date.
- Scope a decision with a file, directory ending in `/`, `*` within one path
  segment, `**` as a whole segment, or an exact `config:`, `contract:`, or
  `module:` symbol.

## Check repository health

```text
python "<skill>/scripts/synapse.py" --project "<project>" check
```

Resolve diagnostics in the referenced record or source document. Both `check`
and `recall` accept `--as-of YYYY-MM-DD` and default to the current UTC date.
Older project notes can be referenced explicitly as evidence or used via
`--from-doc` when they contain a decision paragraph.
