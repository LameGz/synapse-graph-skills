"""Reproducible mechanism checks. This is not a benchmark of language models."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "synapse-graph-memory"
LEDGER = SKILL / "examples/ledger"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))

from impact import impact
from recall import matches_scope
from store import load, read_source, require_clean
from verification import catalog


REFUND = "src/payment/refund.ts"
HOST = "adapters/install_adapter.py"
CODE = "synapse-graph-memory/scripts/"
LEGACY = "config:LEGACY_REPLAY_QUOTA"
MODES = ("literal", "flat", "expanded", "graph")


def case(name, project, paths, checks, *, symbol=None, gaps=(), date=None):
    return dict(name=name, project=project, paths=paths, expected=set(checks.split()),
                symbols=[symbol] if symbol else [], gaps=set(gaps),
                date=date or ("2026-06-15" if project == LEDGER else "2026-12-12"))


CASES = (
    case("refund-file", LEDGER, [REFUND], "day_cut rounding"),
    case("refund-amount", LEDGER, [REFUND], "day_cut rounding", symbol="module:refundAmount"),
    case("receipt-only", LEDGER, [REFUND], "", symbol="module:refundReceiptId",
         gaps=["unmapped_path", "unmapped_symbol"]),
    case("close-batch", LEDGER, ["src/ledger/close.ts"], "day_cut", symbol="module:closeBatch"),
    case("wrong-file", LEDGER, ["src/ledger/close.ts"], "", symbol="module:refundAmount",
         gaps=["unmapped_path", "unmapped_symbol"]),
    case("wrong-function", LEDGER, [REFUND], "", symbol="module:closeBatch",
         gaps=["unmapped_path", "unmapped_symbol"]),
    case("legacy-setting", LEDGER, [], "handoff", symbol=LEGACY, gaps=["source_unbound"]),
    case("legacy-boundary", LEDGER, [], "handoff", symbol=LEGACY, date="2026-06-30", gaps=["source_unbound"]),
    case("expired-setting", LEDGER, [], "", symbol=LEGACY, date="2026-07-01", gaps=["expired", "source_unbound"]),
    case("unknown", LEDGER, ["src/other.sql"], "", gaps=["unmapped_path", "source_missing"]),
    case("hosts", ROOT, [HOST], "host_paths archive unpacked"),
    case("runtime", ROOT, [CODE + "recall.py"], "expiry scope archive unpacked"),
    case("release", ROOT, [".github/workflows/release.yml"], "archive unpacked"),
    case("mixed", ROOT, [HOST, "README.md"], "host_paths archive unpacked", gaps=["unmapped_path"]),
    case("docs-only", ROOT, ["README.md"], "", gaps=["unmapped_path"]),
)


def baselines(task):
    """Share facts including ADRs, verification notes, labels and test selectors."""
    project = task["project"]
    rows, issues = load(project)
    require_clean(issues)
    items = catalog(project)
    needles = [Path(path).stem.casefold() for path in task["paths"]] + [
        symbol.split(":", 1)[1].casefold() for symbol in task["symbols"]]
    literal, flat, expanded = set(), set(), set()
    retired = {old for row in rows.values() if row.published for old in row.data["supersedes"]}
    for row in rows.values():
        if row.id in retired or not row.published or row.expired(task["date"]):
            continue
        rule, issue = read_source(project, row)
        if issue:
            raise ValueError(str(issue))
        ids = row.data.get("verified_by", [])
        text = json.dumps([row.data, row.body, rule, [items[key] for key in ids]], ensure_ascii=False)
        if any(needle in text.casefold() for needle in needles):
            literal.update(ids)
        # Direct lookup on current rows includes glob, symbol, date and retirement filtering.
        if matches_scope(row, task["paths"], set(task["symbols"])):
            flat.update(ids)
        # Stronger control: materialize a flat lookup including every prior alias.
        # Expand backwards once per live row, independently of the planner's traversal.
        aliases = [row]
        for alias in aliases:
            aliases.extend(rows[key] for key in alias.data["supersedes"])
        if any(matches_scope(alias, task["paths"], set(task["symbols"]), row) for alias in aliases):
            expanded.update(ids)
    return literal, flat, expanded


def evaluate(task):
    plan = impact(task["project"], task["paths"], task["symbols"], task["date"])
    actual = {item["id"] for item in plan["checks"]}
    gaps = {gap["code"] for gap in plan["gaps"] if gap["code"] != "missing"}
    missing = {(gap["check"], gap["environment"]) for gap in plan["gaps"] if gap["code"] == "missing"}
    required = {(c["id"], env) for c in plan["checks"] for env in c["environments"]}
    if (actual != task["expected"] or gaps != task["gaps"] or missing != required
            or plan["state"] != "open" or plan["ci_policy"] != "keep_full_suite"):
        raise ValueError(f"{task['name']}: unexpected plan {plan!r}")
    return (*baselines(task), actual), gaps


def environment_probe():
    """A simulated skipped job must stay visible even when other jobs report success."""
    args = ROOT, [HOST], [], "2026-12-12"
    plan = impact(*args)
    results = [dict(check=c["id"], environment=env, status="passed", evidence="simulation")
               for c in plan["checks"] for env in c["environments"]]
    skip = next(r for r in results if (r["check"], r["environment"]) == ("host_paths", "windows"))
    skip["status"] = "skipped"
    receipt = dict(version=1, plan_id=plan["plan_id"], results=results)
    checked = impact(*args, receipt=receipt)
    if checked["gaps"] != [dict(code="skipped", check="host_paths", environment="windows")]:
        raise ValueError("missing skip in simulated Windows job")
    print(json.dumps({"simulation": "skipped Windows job", "gaps": checked["gaps"]}))


def main():
    totals = {name: dict(exact=0, extra=0, missed=0) for name in MODES}
    for task in CASES:
        groups, gaps = evaluate(task)
        expected = task["expected"]
        details = {}
        for name, selected in zip(MODES, groups):
            totals[name]["exact"] += selected == expected
            totals[name]["extra"] += len(selected - expected)
            totals[name]["missed"] += len(expected - selected)
            details[name] = sorted(selected)
        print(json.dumps(dict(case=task["name"], expected=sorted(expected), **details, gaps=sorted(gaps))))
    environment_probe()
    print(json.dumps(dict(cases=len(CASES), summary=totals)))


if __name__ == "__main__":
    main()
