# Synapse Graph Memory

[简体中文](README.zh-CN.md)

Synapse gives coding agents repository decisions before they edit code. It uses
Python 3.10+ and three explicit commands. Decision records live in
`.synapse/records/<id>.md` and travel with the repository in Git.

## Try the Ledger example

From this checkout, run the examples with the fixed snapshot date.

```text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger recall --paths src/payment/refund.ts --as-of 2026-06-15
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger recall --query LEGACY_REPLAY_QUOTA --as-of 2026-07-01
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger check --as-of 2026-06-15
```

The first query finds the rounding decision and the settlement cutoff that
applies to refunds. The second follows the retry chain to an expired terminal
decision and emits an `expired_notice`.

## Install declarative instructions

```text
python adapters/install_adapter.py list
python adapters/install_adapter.py codex --project "path to project"
```

| Host | Project file |
| --- | --- |
| `codex` | `AGENTS.md` |
| `claude-code` | `CLAUDE.md` |
| `gemini-cli` | `GEMINI.md` |
| `cursor` | `.cursor/rules/synapse.mdc` |

Pass `--synapse-root "path to unpacked/synapse-graph-memory"` to use an
unpacked [skill archive](synapse-graph-memory.skill). The installer maintains a
marked region in the host file. An existing unmarked Cursor rule with user
content needs to be moved or renamed before installation. Host setup installs
documents only. Decision writes require an explicit `remember` command.

## Record and retrieve decisions

```text
python synapse-graph-memory/scripts/synapse.py --project "path to project" remember --id rec_day_cut --title "Settlement cutoff" --from-doc "docs/day-cut.md#Daily sealing" --applies-to "src/payment/refund*"
python synapse-graph-memory/scripts/synapse.py --project "path to project" recall --paths "src/payment/refund.ts"
```

`--from-doc` uses the first paragraph under the unique ADR heading and adds
that pointer to evidence. Use `--rule`, `--why`, `--verify`, and `--evidence`
for a standalone decision. Use `--json -` for a UTF-8 JSON object on stdin or
`--json <file>` for a file. See the [skill](synapse-graph-memory/SKILL.md) for the
field schema and repeated flags.

Publishing a successor writes its `supersedes` list. The old files retain
their original bytes. `--replace` edits a record with the same ID, keeps
`created`, and changes `updated` only when the record changes. An active
decision remains valid through its `valid_until` date in UTC.

`recall` and `check` are read-only. `recall` emits UTF-8 JSON Lines and
emits zero bytes if no item fits. The flag `--budget-tokens` imposes a
conservative **byte cap**, including encoding, JSON punctuation, escapes, and
newlines. Its default is 450. `--limit` defaults to three. Use `--mode no-graph`
to compare against the same lexical search with no graph edges.

`check` reports malformed records, invalid graph edges or ADR references,
missing evidence, unmatched scopes on current decisions, and overdue active
terminals. Both read commands accept `--as-of YYYY-MM-DD`.

## Upgrade older projects

This release removes three companion skills, hook installation, automatic
recording, and the legacy MAP and SQLite runtime. Select decisions from your
old notes and migrate them explicitly. See the [release notes](RELEASE_NOTES.md)
for a migration from the previous payment node and the five Claude Code hooks
to clean up.

## Verify and evaluate

```text
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python evals/bench.py
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
```

The offline benchmark compares native text search, lexical recall, each edge
in isolation, and both edges. Native searches only the example source and ADRs
with `rg` or a Python literal-search proxy. Its byte count is raw search output.
Graph byte counts measure JSON Lines. Precision counts current decisions,
empty-task false positives count active output, and expiration notices remain
visible in the per-task results. Latency includes the native `rg` subprocess
and measures graph retrieval in process.

Regenerate the archive with `python scripts/build_dist.py --package`.
