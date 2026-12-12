# Synapse Graph Memory release notes

## Change impact and verification

Synapse now builds a verification plan from project decisions and changed
files. Start with the [installer walkthrough](README.md#try-it-on-a-real-file)
or [中文上手指南](docs/impact.md) before migrating existing records.

- Use `impact` to trace a file, symbol or Git change to current decisions,
  named checks, required environments and unresolved risks. Keep full CI.
- `recall --include-verify` includes verification notes when they fit.
  Full impact plans have no recall byte limit.
- Upgrade readers and host instructions first. Existing valid MVG records
  can remain in place. Optional `symbols` and `verified_by` fields need the
  new reader. Check in the project catalog before publishing linked checks.
- Run `check` and repair ambiguous sources, unknown sections, missing
  evidence, linked storage, noncanonical filenames and dangling references.
  Move nested rule headings to level three. Do not publish two Rule sources.
- `--replace` needs an existing ID. Omitted status, scope and expiry are
  preserved. Reaffirm published `supersedes` links explicitly.
- The distribution now includes its installer and examples. Reinstall
  host instructions from the retained skill location. Run at project root.
- Back up untracked notes first. For rollback, restore the matching
  records, catalog, host blocks and package from before migration.
  Preserve subsequent decisions separately for review.

## Earlier MVG migration from v1.x

The MVG release replaced the previous Synapse runtime with a Python 3.10+
standard-library skill. It removes the Daily Note, Init, and Timeline skills and
the automatic recording, MAP, SQLite, background processes, and synchronous
hooks. The four host adapters install declarative rules.

## Migrate a previous decision

The previous Solo SaaS fixture had a recorded decision in
`meta/mod_payment.md` under **Key Decisions**, dated 2026-05-12. The
decision said that payment callbacks update subscription status asynchronously.
To retain it in a project with that fixture, use its old Markdown as
evidence and explicitly write the decision.

```text
python synapse-graph-memory/scripts/synapse.py --project "solo-saas" remember --id rec_payment_callback --title "Asynchronous subscription updates" --rule "Update subscription status asynchronously when a payment callback succeeds." --why "Document the payment callback contract alongside the implementation." --verify "Check that a successful callback updates the subscription status." --applies-to "src/payment/routes.ts" --evidence "meta/mod_payment.md#Key Decisions"
```

For an existing decision paragraph under a unique ADR heading, use
`--from-doc "docs/payment-callback.md#Decision"`. Synapse follows that reference
at recall time. Migrate each live decision explicitly and use
`--supersedes <old_id>` when publishing its successor. Legacy files are kept
in the project and can still be cited.

## Remove previous Claude Code hook entries

Inspect `.claude/settings.json` in the project or the settings file where
you previously installed Synapse. Under `hooks`, remove only command entries
whose path points to the legacy Synapse scripts.

| Event | Matcher | Legacy command |
| --- | --- | --- |
| `SessionEnd` | Empty | `scripts/hooks/session-end.sh` |
| `UserPromptSubmit` | Empty | `scripts/prefetch_context.py` |
| `PreToolUse` | `Read` | `scripts/hooks/pre-read-check.sh` |
| `PreToolUse` | `Write\|Edit` | `scripts/hooks/pre-modify-check.sh` |
| `PostToolUse` | `Write\|Edit` | `scripts/hooks/post-tool-use.sh` |

Paths can be absolute or relative. Delete matcher groups or event keys that
become empty, keep other hooks and settings, and validate the JSON. Then run
`python adapters/install_adapter.py claude-code --project "path to project"`
to install the new `CLAUDE.md` instructions.
