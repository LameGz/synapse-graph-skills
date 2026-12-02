# Synapse Graph Memory

**Git-tracked decision memory for coding agents — two directed edges, three commands, zero daemons.**

[![CI](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml/badge.svg)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml)
[![Lint](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml/badge.svg)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[简体中文](README.zh-CN.md) · [Skill Guide](synapse-graph-memory/SKILL.md) · [Release Notes](RELEASE_NOTES.md)

Synapse helps coding agents (**Claude Code**, **Codex**, **Cursor**, **Gemini CLI**) retrieve active, evidence-backed engineering constraints *before* editing code.

- **One source of truth**: Plain Markdown records in `.synapse/records/<id>.md` committed alongside your code and ADRs.
- **Two directed edges**: `applies_to` routes hidden constraints to file paths or symbols; `supersedes` redirects obsolete decisions to the current terminal rule without resurrecting retired ancestors.
- **Three explicit commands**: `remember`, `recall`, `check` — implemented in ~835 lines of pure Python 3.10+ standard library with zero third-party packages, zero background daemons, and zero synchronous tool hooks.

---

## Why Synapse

Most engineering memory tools fail by duplicating things that already work better elsewhere:

- **Code structure** ("who calls this function?", "what breaks if I rename this column?") belongs to LSP, Tree-sitter, SCIP, and code-graph indexers. Hand-maintaining code topology in Markdown always rots.
- **Host-local memory** (`CLAUDE.md`, `.cursor/rules`, Auto-Memory, `~/.codex/memories`) stays siloed per tool and has no concept of decision supersession or expiry—old rules linger and contradict new ones.

Synapse narrows down to the exact gap between code indexes and static rules:

1. **Zero-overlap cross-boundary constraints (`applies_to`)** — You edit `src/payment/refund.ts`, but the settlement day-cut rule lives in `docs/day-cut.md` with no shared keywords. A scoped `applies_to` edge delivers the constraint right at the edit entry point.
2. **Temporal validity & supersession (`supersedes` + `valid_until`)** — You search an old config key (`LEGACY_REPLAY_QUOTA`) and hit `v1`. Synapse walks the published `supersedes` chain to `v3`, and once `v3` expires it emits an `expired_notice` instead of silently resurrecting `v1` or `v2`.

---

## How It Works

```text
  .synapse/records/*.md  (1 record type, Git-tracked)
         │       └─ optional --from-doc pointer -> docs/adr/*.md#<Heading>
         ▼
  synapse.py recall --paths <files> --query <text>
         ├─ 1. Lexical match (title + tags + rule/body; CJK bigrams + intact paths/symbols)
         ├─ 2. Edge 1: applies_to  (exact path, dir/, *, **, or config:/contract:/module: symbol)
         ├─ 3. Edge 2: supersedes  (transitive redirect to published terminal; expiry never revives old rules)
         └─ 4. Hard UTF-8 byte cap (default 450 bytes, max 3 JSONL rows; never truncates a rule mid-sentence)
         ▼
  UTF-8 JSON Lines stdout -> Claude Code / Codex / Cursor / Gemini CLI
```

---

## Quick Start (60 Seconds)

Clone the repository and run the built-in [Ledger example](synapse-graph-memory/examples/ledger/) (requires Python 3.10+ only):

```bash
git clone https://github.com/LameGz/synapse-graph-skills.git
cd synapse-graph-skills

# 1. Cross-boundary recall: editing refund.ts surfaces both refund precision AND settlement day-cut
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  recall --paths src/payment/refund.ts --as-of 2026-06-15

# 2. Supersession chain: querying a v1 config key redirects v1 -> v2 -> v3
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  recall --query LEGACY_REPLAY_QUOTA --as-of 2026-06-15

# 3. Expiry without resurrection: after v3's valid_until (2026-06-30), only an expired_notice is emitted
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  recall --query LEGACY_REPLAY_QUOTA --as-of 2026-07-01

# 4. Read-only graph & repository health check
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  check --as-of 2026-06-15
```

### Real Output from the Commands Above

Command 1 (`--paths src/payment/refund.ts --as-of 2026-06-15`):

```json
{"id":"rec_rounding","title":"Refund precision","matched_via":["applies_to","lexical"],"rule":"Round once after summing refund lines.","evidence":["src/payment/refund.ts"],"why":"Per-line rounding drifts from the total."}
{"id":"rec_cutoff","title":"Settlement day boundary","matched_via":["applies_to"],"rule":"Seal each batch at 23:00 UTC. Post later events to the following business day.","evidence":["docs/day-cut.md#Daily sealing"]}
```

Command 2 (`--query LEGACY_REPLAY_QUOTA --as-of 2026-06-15`):

```json
{"id":"rec_retry_v3","title":"Durable queue handoff","matched_via":["lexical"],"rule":"Enqueue failed deliveries once. A durable worker owns subsequent attempts.","evidence":["docs/retry-v2.md#Queue handoff"],"redirected_from":["rec_retry_v1"]}
```

Command 3 (`--query LEGACY_REPLAY_QUOTA --as-of 2026-07-01`):

```json
{"id":"rec_retry_v3","title":"Durable queue handoff","kind":"expired_notice","valid_until":"2026-06-30","redirected_from":["rec_retry_v1"]}
```

---

## Install Host Instructions

Synapse integrates declaratively across coding agents—no synchronous tool hooks, no background watchers, and no silent auto-writes:

```bash
python adapters/install_adapter.py list
python adapters/install_adapter.py codex --project "/path/to/your-project"
```

| Host | Target Project File | Integration Mode |
| --- | --- | --- |
| `codex` | `AGENTS.md` | Managed `<!-- synapse:begin/end -->` block |
| `claude-code` | `CLAUDE.md` | Managed `<!-- synapse:begin/end -->` block |
| `gemini-cli` | `GEMINI.md` | Managed `<!-- synapse:begin/end -->` block |
| `cursor` | `.cursor/rules/synapse.mdc` | Managed Cursor rule file |

- **Using the release package**: Unpack [synapse-graph-memory.skill](synapse-graph-memory.skill) anywhere and pass `--synapse-root "/path/to/unpacked/synapse-graph-memory"`.
- **Safe updates**: Re-running the installer is idempotent, preserves your custom sections, BOM, and line endings, and refuses to overwrite conflicting markers or unmarked user-authored Cursor rules.

---

## Record Format & Graph Rules

Records live in `.synapse/records/<id>.md` (`id` matches `rec_[a-z0-9][a-z0-9_-]*`). You can either write a short standalone card (body ≤ 30 lines) or point directly to an existing ADR heading with `--from-doc` so you never duplicate prose:

### Standalone Record (`rec_rounding.md`)

```markdown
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
```

### Thin ADR Pointer (`rec_cutoff.md` via `--from-doc`)

```markdown
---
id: rec_cutoff
title: Settlement day boundary
status: active
created: 2026-06-01
updated: 2026-06-01
evidence:
  - "docs/day-cut.md#Daily sealing"
applies_to:
  - src/payment/refund*
source_doc: "docs/day-cut.md#Daily sealing"
---
```

When `docs/day-cut.md` is edited under `## Daily sealing`, the next `recall` immediately returns the updated paragraph.

### Graph Semantics

- **Stored statuses**: `draft`, `active`, `expired`. `superseded` is always derived at read time and never written to disk.
- **Single-file atomic writes**: Publishing a successor only writes the new file's `supersedes` list under a cross-platform lock (`.synapse/.lock`) via same-directory temp file + `os.replace`. Old record bytes stay untouched.
- **Strict topology invariants**: Self-loops, cycles, missing targets, superseding a `draft`, or two published successors for the same predecessor are rejected. A `draft` successor never shadows an active decision.
- **Expiry rules**: A record stays valid *on* its `valid_until` date (UTC) and expires the next day. Expiring a terminal record emits `expired_notice` without a rule and never revives superseded ancestors.

---

## CLI Reference

All commands accept `--project <dir>` (default `.`). Read commands (`recall`, `check`) are strictly read-only, never create `.synapse/` or locks, and disable `__pycache__` writes.

### `remember` — Explicitly Record or Replace a Decision

```bash
# Point directly to an existing ADR heading (recommended when an ADR exists)
python synapse-graph-memory/scripts/synapse.py --project . remember \
  --id rec_day_cut \
  --title "Settlement cutoff" \
  --from-doc "docs/day-cut.md#Daily sealing" \
  --applies-to "src/payment/refund*"

# Publish a standalone decision that supersedes an earlier record
python synapse-graph-memory/scripts/synapse.py --project . remember \
  --id rec_retry_v2 \
  --title "Bounded exponential retry" \
  --rule "Cap webhook retries at 3 attempts with exponential backoff." \
  --why "Immediate retries amplify downstream incidents." \
  --verify "Trigger a 503 webhook and assert 3 attempts max." \
  --evidence "docs/retry-v2.md" \
  --supersedes rec_retry_v1

# Structured JSON input from stdin (ideal for coding agents)
python synapse-graph-memory/scripts/synapse.py --project . remember --json - < decision.json
```

Use `--replace` to amend wording or evidence on an existing ID (preserves `created`, updates `updated` only on substantive change). To change the meaning of a published decision, create a new ID with `--supersedes`. See [SKILL.md](synapse-graph-memory/SKILL.md) for the full field list.

### `recall` — Retrieve Active Constraints

```bash
python synapse-graph-memory/scripts/synapse.py --project . recall \
  --paths src/payment/refund.ts \
  --query "config:REFUND_RETRY_MAX" \
  --limit 3 \
  --budget-tokens 450 \
  --mode mvg \
  --as-of 2026-06-15
```

- Output is UTF-8 JSON Lines (`0` bytes and exit `0` when nothing matches).
- `--budget-tokens` is a conservative **UTF-8 byte cap** on serialized stdout (including JSON punctuation, escapes, and newlines; default `450`). When an entry exceeds remaining budget, Synapse drops optional `why`, then keeps only the first `evidence` item, and skips the entry altogether if the full `rule` + one evidence pointer still won't fit.
- `--mode no-graph` disables both `applies_to` and `supersedes` while keeping the exact same lexical matcher, date filter, and budget for fair A/B comparison.

### `check` — Validate Graph & Repository Integrity

```bash
python synapse-graph-memory/scripts/synapse.py --project . check [--as-of YYYY-MM-DD]
```

Exits `0` when healthy and `1` with `path:line: code: reason` diagnostics for malformed frontmatter, duplicate IDs, filename mismatches, broken/cyclic/forked `supersedes` edges, invalid `source_doc` headings, missing local evidence files, overdue active terminals, or active terminal `applies_to` paths/globs that match zero repository files.

---

## What Synapse Explicitly Does NOT Do

- **No code topology or AST graphs** — Use LSP, Tree-sitter, SCIP, Aider Repo Map, CodeGraph, or GitNexus for call chains and symbol impact.
- **No background daemons or file watchers** — Zero long-running processes.
- **No synchronous tool hooks or auto-recording from git diffs** — Raw file diffs belong in `git log`, not long-term decision memory.
- **No vector database or SQLite index** — Plain Git-tracked Markdown is fast enough for repository decisions (p95 ~10 ms on the fixture) and fully reviewable in pull requests.

---

## Verification & Offline Ablation Benchmark

Run the full offline verification suite (pure Python stdlib, no Bash or third-party tools required):

```bash
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python evals/bench.py
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
```

The deterministic 8-task fixture in [evals/tasks.jsonl](evals/tasks.jsonl) runs a 5-way ablation comparing native literal search (`rg` or stdlib fallback), lexical-only `no-graph`, `applies-to-only`, `supersedes-only`, and full `mvg`:

| Mode | Hidden Constraint `Recall@3` | Active `Precision@3` | Empty-Task False Positive | Obsolete Returned as Active |
| --- | ---: | ---: | ---: | ---: |
| Native literal search | 0.00 | 0.50 | 25% | 2 |
| `no-graph` (lexical only) | 0.00 | 0.60 | 25% | 2 |
| `applies-to-only` | 0.50 | 0.67 | 25% | 2 |
| `supersedes-only` | 0.50 | 1.00 | 0% | 0 |
| **`mvg` (`applies_to` + `supersedes`)** | **1.00** | **1.00** | **0%** | **0** |

> These numbers verify contract behavior on the built-in 8-task Ledger fixture—they are **not** a claim of general production accuracy. Use [evals/bench.py](evals/bench.py) with tasks drawn from your own repositories to measure real-world lift.

Rebuild the distributable archive after editing skill files:

```bash
python scripts/build_dist.py --package
```

---

## Repository Layout

```text
synapse-graph-memory/
  SKILL.md                     # Concise agent protocol (<=120 lines)
  scripts/
    model.py                   # Strict frontmatter parser, path safety, ADR heading reader
    store.py                   # Cross-platform lock, atomic writes, topology & health check
    recall.py                  # Shared lexical matcher, applies_to, supersedes, byte budget
    synapse.py                 # CLI entrypoint: remember | recall | check
  examples/ledger/             # Deterministic 6-record fixture with ADRs and source files
synapse-graph-memory.skill     # Single-root distributable skill archive
adapters/
  install_adapter.py           # Declarative installer for Codex, Claude Code, Gemini CLI, Cursor
  hosts/                       # Shared instruction & Cursor rule templates
scripts/build_dist.py          # Single-source packager & read-only byte verifier
tests/                         # 30 unit, concurrency, distribution, and line-budget tests
evals/                         # 5-way offline ablation benchmark (bench.py + tasks.jsonl)
```

---

## Upgrading from Legacy v1.x

This release removes the three companion skills (`synapse-daily-note`, `synapse-init`, `synapse-timeline`), Bash scripts, automatic session recording, synchronous hooks, `MEMORY_MAP.*`, and the SQLite cache.

Your existing `meta/*.md` files are never modified automatically. See [RELEASE_NOTES.md](RELEASE_NOTES.md) for a step-by-step migration example from a legacy payment node and instructions for cleaning up the five older Claude Code hooks from `.claude/settings.json`.

---

## License

[MIT License](LICENSE) · See [NOTICE](NOTICE) for attribution.
