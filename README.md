# Synapse

**Which tests should run for this change?** Synapse helps coding agents trace changed files and symbols to project decisions, the tests those decisions require, and the environments still missing results.

[简体中文](README.zh-CN.md) · [Agent guide](synapse-graph-memory/SKILL.md) · [Worked example in Chinese](docs/impact.md) · [Benchmark](docs/benchmark.md) · [Migration](RELEASE_NOTES.md)

[![Test](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml/badge.svg?branch=master)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml)
[![Lint](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml/badge.svg?branch=master)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml)

## Try it on a real file

You're changing the installer. The Linux build passed. Did anyone check whether reinstalling on Windows preserves the user's own instructions?

Ask Synapse about its own installer. The CLI uses Python 3.10+ and the standard library. No model or package installation is required.

```sh
git clone https://github.com/LameGz/synapse-graph-skills.git
cd synapse-graph-skills
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --format text
```

```mermaid
flowchart LR
    I["install_adapter.py"] --> P["Preserve user instructions"]
    I --> D["Ship the tested code"]
    P --> H["Reinstall on four hosts"]
    P --> U["Install from the archive"]
    D --> U
    D --> A["Rebuild in isolation"]
```

Both [host compatibility](.synapse/records/rec_paths.md) and [distribution policy](.synapse/records/rec_distribution.md) require installing from the archive. Synapse keeps both reasons, lists the shared check once and looks up its tests and environments in the [catalog](.synapse/checks.json).

| Check | Linux | macOS | Windows |
| --- | :---: | :---: | :---: |
| `archive` · Rebuild in isolation and compare archive contents | Missing | — | — |
| `host_paths` · Reinstall through an alias and preserve text and line endings | Missing | Missing | Missing |
| `unpacked` · Run the packaged CLI in a path with spaces and Unicode | Missing | Missing | Missing |

With no results supplied, the plan is `open` with seven gaps. Reporting a Linux build still leaves the Windows reinstall unverified. **Synapse plans checks and compares reports. Your test runner executes them. Keep full CI enabled.**

## What survives a handoff

The next agent can read the same decisions, evidence and history from Git. The graph lives in two kinds of files.

| File | What it holds |
| --- | --- |
| [`.synapse/records/<id>.md`](.synapse/records/) | One decision per Markdown file. Record the rule, rationale, verification steps and evidence. Give it a file, directory or symbol scope. Use `supersedes` to link to a decision it replaces. |
| [`.synapse/checks.json`](.synapse/checks.json) | The catalog referenced by `verified_by`. Each check describes a scenario, required environments and an optional test location. Manual checks work too. |

**Can an old config key find the current rule?** Try the Ledger example with a fixed date for the expiry check.

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --symbols config:LEGACY_REPLAY_QUOTA --as-of 2026-06-15 --format text
```

```text
config:LEGACY_REPLAY_QUOTA -> rec_retry_v1 -> rec_retry_v2 -> rec_retry_v3
```

Two replacements lead to the [queue handoff rule](synapse-graph-memory/examples/ledger/docs/retry-v2.md#queue-handoff). Enqueue a failed delivery once and leave retries to the durable worker. Change the date to `2026-07-01` and the latest rule has expired. Synapse flags it for review and keeps its predecessors retired. A symbol alone can trace history. Matching results to a plan also requires source paths.

Synapse reads the graph locally. Writing a decision requires an explicit `remember` command. It never records conversations, uploads code or starts a background service. There is no database to provision.

## Use it in your project

Run the installer from this checkout or from the `synapse-graph-memory` directory inside the [ZIP-compatible skill](synapse-graph-memory.skill). Replace `../my-project` with your existing project.

```sh
python adapters/install_adapter.py codex --project "../my-project"
```

| Agent | Installer argument | Destination |
| --- | --- | --- |
| Codex | `codex` | `AGENTS.md` |
| Claude Code | `claude-code` | `CLAUDE.md` |
| Cursor | `cursor` | `.cursor/rules/synapse.mdc` |
| Gemini CLI | `gemini-cli` | `GEMINI.md` |

The installer maintains a marked block of instructions. Keep the skill directory in place and reinstall if the directory or Python interpreter moves. Run the generated commands from the target project root.

1. **Start with a missed regression.** Define a check and use `remember` to save a reviewed decision. Follow the [first decision example](synapse-graph-memory/SKILL.md#record-only-approved-facts), run `check` to validate the links and commit the records and catalog together.
2. **Before editing**, use `recall --paths src/payment/refund.ts --include-verify` for brief context. For the full plan, `impact --paths src/payment/refund.ts --symbols module:refundAmount` narrows the scope to one responsibility in the file.
3. **After editing**, run `impact --format text` at the Git root. This compares the working tree to HEAD, including nonignored untracked files. Use `--base <ref>` for a different starting point or explicit paths without Git. `--history 50` adds co-change hints.
4. **Reconcile results.** Run tests separately. Supply the current `plan_id`, check, environment and evidence in the [results format](synapse-graph-memory/SKILL.md#after-an-edit). Repeat the same query on the same evaluation date with `--results ../results.json`. Keep the file outside the worktree.

Exit code zero means the command succeeded. `no_changes` means the input was empty. For `open`, inspect `gaps`. With `reported_pass`, every selected check has a matching external pass report. Undocumented dependencies can still go undetected.

## What did the graph add?

At commits 20, 40 and 60 of a synthetic Python checkout service, we predicted tests for the same ten function changes before injecting each change and running the full suite. We observed 33 test file failures.

| Method | Failures selected in advance | Missed |
| --- | ---: | ---: |
| CodeGraph function impact | 24 / 33 | 9 |
| Synapse explicit checks | 18 / 33 | 15 |
| Union of both lists | **30 / 33** | **3** |

The six additional hits came from two documented subprocess interactions. Both tools missed an undocumented subprocess call at every checkpoint. On a separate set of 24 retrieval queries, Synapse and Mem0 each ranked the right decision first 15 times, with different results on old keys and paraphrases.

These are repeated observations on one project. The scoring script combines the lists. Synapse has no built-in CodeGraph or Mem0 integration. [Inspect the experiment, individual observations and scoring instructions](docs/benchmark.md).

## Development

```sh
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python synapse-graph-memory/scripts/synapse.py check
python evals/bench.py
python evals/impact_bench.py
```

After changing packaged files, rebuild with `python scripts/build_dist.py --package`. See the [design](docs/superpowers/specs/2026-12-12-synapse-impact-design.md) and [implementation plan](docs/superpowers/plans/2026-12-12-synapse-impact.md) for details.

[MIT license](LICENSE) · [Notices](NOTICE)
