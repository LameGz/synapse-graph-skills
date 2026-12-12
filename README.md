# Synapse Graph Memory

**What could this change affect, which tests should run, and what still needs verification?**

[简体中文](README.zh-CN.md) · [Agent guide](synapse-graph-memory/SKILL.md) · [Protocol and examples in Chinese](docs/impact.md) · [Migration](RELEASE_NOTES.md)

Synapse connects changed files and symbols to reviewed decisions, test locations and environment requirements. The graph lives in Markdown and a small JSON catalog in your repository. A successor can retire an old decision while preserving the path that led you to it.

Run locally with Python 3.10+ and its standard library. Git is optional for explicit paths. Synapse does not run tests, upload code, install hooks, or require a database. Use your own language tools and test runner.

## Try it in this checkout

```sh
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --format text
```

The installer is subject to [host rules](.synapse/records/rec_paths.md) and [distribution policy](.synapse/records/rec_distribution.md). Both require an unpacked installation check. The plan preserves both reasons and lists that check once.

| Check | Behavior to verify | Required environments |
| --- | --- | --- |
| `host_paths` | Reinstall four hosts through aliased paths and preserve user-authored bytes | Windows, macOS, Linux |
| `unpacked` | Install from an archive in a Unicode path with spaces and invoke the CLI | Windows, macOS, Linux |
| `archive` | Rebuild in isolation and compare archive members | Linux |

The [catalog](.synapse/checks.json) points to the tests. Without results, all seven environments across these checks are open. A Linux result cannot cover a skipped Windows job. Keep full CI enabled.

## Explore the Ledger example

Run from the checkout root with the example's historical evaluation date.

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundAmount --as-of 2026-06-15 --format text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundReceiptId --as-of 2026-06-15 --format text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --symbols config:LEGACY_REPLAY_QUOTA --as-of 2026-06-15 --format text
```

- Refund amount changes surface two manual scenarios covering rounding and the UTC business date. The receipt ID in the same file has no known mapping. That gap remains visible.
- The legacy setting leads through three generations to the queue handoff decision. Change the date to `2026-07-01` to see the expired terminal. Its predecessors stay retired.
- Only a file-backed plan can reconcile results. An unbound symbol can still be used to explore policy history.

## Add it to a project

From the checkout or the extracted `synapse-graph-memory` directory in the [ZIP-compatible skill](synapse-graph-memory.skill), run the installer for an existing project.

```sh
python adapters/install_adapter.py list
python adapters/install_adapter.py codex --project "path/to/project"
```

Hosts include `codex`, `claude-code`, `cursor` and `gemini-cli`. The installer maintains a marked block and stops on conflicting markers. Run the generated commands from the target project root. Keep the skill directory in place. Reinstall after changing machines, interpreter or skill location.

### Daily workflow

1. Before editing, use `recall --paths src/pay.ts --include-verify` for bounded context. For all known checks, use `impact --paths src/pay.ts`. A single path plus `--symbols module:total` narrows annotated scopes.
2. After editing, run `impact` at the Git root. It includes uncommitted tracked changes and nonignored untracked paths. Use `--base <revision>` for the worktree relative to that exact commit. `--history 50` adds co-change hints. Names and history only suggest candidates.
3. Run authorized tests separately. Repeat the same plan with `--results <file>` or `--results -`. Keep results outside the working tree. Use the JSON `plan_id`, one result per check and environment, and a reference for each pass. See the [JSON examples](synapse-graph-memory/SKILL.md).
4. A successful command can return `open`. Review `gaps` for missing, failed, skipped or stale results, unmapped changes and invalid references. `reported_pass` records external reports for the selected checks. `no_changes` indicates empty input.
5. After review, use `remember` for decisions and `check` for project health. Commit `.synapse/records/*.md`, `.synapse/checks.json` and relevant ADRs together. Start with one regression that reviewers often miss.

The graph covers declared scopes. Test selectors are opaque, and plan IDs are checksums over selected inputs. Neither test execution nor full dependency coverage can be inferred from a checksum.

## Verify the distribution

```sh
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python synapse-graph-memory/scripts/synapse.py check
python evals/bench.py
python evals/impact_bench.py
```

Rebuild with `python scripts/build_dist.py --package` after editing packaged files. The offline checks cover eight retrieval tasks and fifteen impact cases. Exact check sets matched in 7 cases for literal search, 13 for direct active scopes, 15 for a flat lookup expanded with predecessor scopes, and 15 for graph traversal. Both extra hits over direct lookup concern the same chain at different dates. These fixtures measure mechanics. Agent performance on unseen repositories remains untested.

[MIT license](LICENSE) · [Design](docs/superpowers/specs/2026-12-12-synapse-impact-design.md) · [Implementation plan](docs/superpowers/plans/2026-12-12-synapse-impact.md)
