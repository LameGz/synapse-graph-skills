<p align="center">
  <img src="docs/assets/banner.en.png" alt="Synapse connects code changes and project decisions to required tests and missing results." width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0F766E?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-2563EB?style=flat-square" alt="Python 3.10+">
  <a href="adapters/install_adapter.py"><img src="https://img.shields.io/badge/agents-4-0F172A?style=flat-square" alt="4 coding agents"></a>
  <a href="tests/"><img src="https://img.shields.io/badge/tests-102%20cases-0F766E?style=flat-square" alt="102 test cases"></a>
  <a href="https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml"><img src="https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml/badge.svg?branch=master" alt="CI"></a>
</p>

<p align="center">
  <b>Synapse helps coding agents remember which changes need which tests.</b><br>
  Give it a file, a function or a Git diff. See the decisions behind the change, the tests they require and where to run them.<br>
  Bring back the results and see what is still open, down to a single skipped Windows check.
</p>

<p align="center">
  <a href="#why-we-built-it">Why Synapse</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#what-we-measured">Results</a> ·
  <a href="#where-the-graph-lives">Storage</a> ·
  <a href="#get-started">Get started</a> ·
  <a href="#documentation">Docs</a> ·
  <a href="README.md">简体中文</a>
</p>

<br>

## Why we built it

Coding agents can read a lot of code. Some of the most important things to know about a change are still hard to find there.

- **You changed the export function. Who remembers to test settlement?** The settlement process launches the exporter in a subprocess. There is no direct import to follow.
- **Does the retry policy from six months ago still apply?** The key changed twice. The original ticket tells you how retries used to work. You need to know which worker owns them now.
- **The build passed. Did anyone try reinstalling on Windows?** A successful Linux build says little about whether Windows users will keep their hand-written instructions.

Synapse stores these connections as **graph memory in your repository**. When the team agrees on a rule, link it to the code it covers, its evidence and the checks that protect it. The next contributor or agent can find that rule from a change, even in a fresh session.

## What to expect

- **People review the rules.** Synapse does not record chats or infer every dependency in a new project. Similar filenames and Git co-change history are hints.
- **Keep full CI enabled.** Synapse creates a plan and checks reports. You or your CI system run the tests. A change with no matching rule stays visible as a gap.
- **The CLI runs locally.** Python 3.10+ and the standard library are enough. Explicit paths work without Git. There is no model key, database or background service to configure.

## How it works

Try the repository's [own installer](adapters/install_adapter.py). This example reads the checked-in decisions without modifying your project.

```sh
git clone https://github.com/LameGz/synapse-graph-skills.git
cd synapse-graph-skills
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --format text
```

<p align="center">
  <img src="docs/assets/architecture.en.png" alt="One installer change matches two decisions. They share a check, leaving three checks across seven required results. A simulated Windows skip leaves the plan open." width="100%">
</p>

1. **Find the rules that apply.** [Host compatibility](.synapse/records/rec_paths.md) requires preserving user edits and line endings. [Distribution policy](.synapse/records/rec_distribution.md) requires shipping the same code the team tested.
2. **Merge the shared check.** Both rules call for installing from the archive. Synapse lists `unpacked` once and keeps both reasons. Reinstalling on four hosts and rebuilding in isolation bring the total to three checks.
3. **Check each environment.** The [catalog](.synapse/checks.json) calls for two checks on three operating systems and one on Linux alone. The command above leaves all seven results open. The diagram shows a **simulation** with six passes and one skipped Windows reinstall. The plan stays `open`.

<details>
<summary>How do I check actual test results against this plan?</summary>

Omit `--format text` to get the plan as JSON. Run the tests and supply the current `plan_id`, check, environment, status and evidence for each pass in the [results format](synapse-graph-memory/SKILL.md#after-an-edit). Keep the report outside the working tree. Use the same query and evaluation date when checking the results.

```sh
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --results ../results.json
```

Exit code zero means the command succeeded. `no_changes` means the input was empty. For `open`, inspect `gaps`. With `reported_pass`, every selected check has a matching external pass report. Run `python evals/impact_bench.py` to reproduce the simulated skip.

</details>

## What we measured

### Two functions in the same file

The [Ledger example](synapse-graph-memory/examples/ledger/) has two functions in `src/payment/refund.ts`. Supplying the symbol changes what the agent sees.

| What changed | What came back | Next step |
| --- | --- | --- |
| `refundAmount` | `rounding` and `day_cut` | Verify that three 0.004 refunds total 0.01 after rounding once. Check the business date around 23:00 UTC. |
| `refundReceiptId` | `unmapped_path` and `unmapped_symbol` | The recorded rules do not cover this function. Look for receipt tests separately. |

<details>
<summary>Run both queries and inspect their output</summary>

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundAmount --as-of 2026-06-15 --format text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundReceiptId --as-of 2026-06-15 --format text
```

</details>

### What did the graph add over 60 commits?

At commits 20, 40 and 60 of a synthetic Python checkout service, we repeated the same ten changes. We asked the tools to select tests before each edit, ran the full suite and restored the original code. We saw 33 test file failures across 36 full suite runs.

<p align="center">
  <img src="docs/assets/benchmark.en.png" alt="CodeGraph selected 24 of 33 observed failures, Synapse selected 18 and the union selected 30. Synapse and Mem0 each ranked the right decision first on 15 of 24 queries." width="100%">
</p>

- **Test selection.** CodeGraph followed the points calculation to balance and checkout tests. Synapse added six hits across the checkpoints from two documented subprocess interactions, export and retry. Both tools missed the undocumented third interaction every time.
- **Decision retrieval.** For original keys, Synapse ranked the current decision first 6/6 times and Mem0 2/6. For Chinese paraphrases they scored 0/9 and 4/9 respectively. Adding the old names to the latest Mem0 records in a follow-up recovered both original-key answers at the last checkpoint.

This was one synthetic project. Mem0 ran with automatic extraction disabled. **30/33 is the union computed by the scoring script.** Synapse alone selected 18/33 and has no built-in CodeGraph or Mem0 integration. Run `python evals/score_long_task.py` to rescore the [observations](evals/long_task.jsonl). See the [method and limitations](docs/benchmark.md).

## Where the graph lives

Open the project root. Each decision has a Markdown file. A JSON catalog lists the checks. You can review both alongside the code.

```text
.synapse/
├── records/
│   ├── rec_paths.md          # When to preserve user instructions
│   ├── rec_distribution.md   # How to verify the distributed package
│   └── rec_recall.md         # When a rule is retired
└── checks.json               # Scenarios, environments and test locations
```

`applies_to` points to a file, directory or project key. `symbols` can narrow a scope to one function. `verified_by` links to the catalog. A replacement decision points to its predecessor with `supersedes`.

**Can an old config key still find today's rule?** Try the Ledger example with a fixed evaluation date.

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --symbols config:LEGACY_REPLAY_QUOTA --as-of 2026-06-15 --format text
```

```text
config:LEGACY_REPLAY_QUOTA -> rec_retry_v1 -> rec_retry_v2 -> rec_retry_v3
```

Two replacements lead to the [queue handoff rule](synapse-graph-memory/examples/ledger/docs/retry-v2.md#queue-handoff). Enqueue a failed delivery once and leave retries to the durable worker. Change the date to `2026-07-01` and the latest rule has expired. Synapse flags it for review and keeps its predecessors retired. A symbol alone can trace history. Matching results to a plan also requires source paths.

## Get started

Run the installer from the checkout root. You can also [download the skill](synapse-graph-memory.skill), extract it as a ZIP and run this from the `synapse-graph-memory` directory inside. Replace `../my-project` with an existing project.

```sh
python adapters/install_adapter.py codex --project "../my-project"
```

| Coding agent | Installer argument | Destination |
| --- | --- | --- |
| Codex | `codex` | `AGENTS.md` |
| Claude Code | `claude-code` | `CLAUDE.md` |
| Cursor | `cursor` | `.cursor/rules/synapse.mdc` |
| Gemini CLI | `gemini-cli` | `GEMINI.md` |

The installer maintains a marked block of instructions. Keep the skill directory in place. Reinstall after moving the directory or changing interpreters. Use the generated commands from the target project root.

1. Start with a regression the team missed. Define its check, save the reviewed rule with `remember` and validate the links with `check`. Commit the catalog and records together. See the [first decision example](synapse-graph-memory/SKILL.md#record-only-approved-facts).
2. Before editing, try `recall --paths src/payment/refund.ts --include-verify --budget-tokens 1800` for context. Use `impact` for the full plan. At the Git root, it compares the working tree to HEAD, including nonignored untracked files.
3. After testing, reconcile the results with `impact --results ../results.json`. Use `--base <ref>` to choose a starting point or `--history 50` for recent co-change hints.

<details>
<summary>Maintainers · Verify the distribution and rebuild the illustrations</summary>

```sh
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python synapse-graph-memory/scripts/synapse.py check
python evals/bench.py
python evals/impact_bench.py
python evals/score_long_task.py
```

Rebuild with `python scripts/build_dist.py --package` after changing packaged files. Keep the Chinese homepage `README.md` and its existing link `README.zh-CN.md` in sync.

The [HTML and SVG template](scripts/readme.html) and [renderer](scripts/render_readme.py) use a real plan and saved benchmark observations. To rebuild all six PNGs on a machine with Edge, Chinese fonts and uv, run the command below. Only the renderer needs Playwright.

```sh
uv run --with playwright==1.55.0 python scripts/render_readme.py --channel msedge
```

</details>

## Documentation

| Guide | When to use it |
| --- | --- |
| [Agent instructions](synapse-graph-memory/SKILL.md) | Integrate an agent, look up a command or supply external results |
| [Worked example in Chinese](docs/impact.md) | Write a record and review scopes, expiry and gaps |
| [Benchmark](docs/benchmark.md) · [Scoring script](evals/score_long_task.py) | Review the CodeGraph and Mem0 comparisons |
| [Design](docs/superpowers/specs/2026-12-12-synapse-impact-design.md) · [Plan](docs/superpowers/plans/2026-12-12-synapse-impact.md) | Explore the implementation and proposed cross-repository trial |
| [Migration notes](RELEASE_NOTES.md) | Upgrade records, remove legacy hooks or roll back |

## Credits

[MemoPPT](https://github.com/LameGz/MemoPPT) inspired the README layout and the [HTML and SVG approach](https://github.com/LameGz/MemoPPT/blob/main/docs/hybrid-diagram-recipes.md) used in these illustrations. Thanks to [CodeGraph](https://github.com/colbymchenry/codegraph) and [Mem0](https://github.com/mem0ai/mem0) for the open-source tools used in the comparisons.

[MIT license](LICENSE) · [Notices](NOTICE)
