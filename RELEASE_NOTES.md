# Synapse MVG release notes

This release replaces the previous Synapse runtime with a Python 3.10+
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
