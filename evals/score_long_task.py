"""Recompute the published scores from saved observations without running the tools."""

import json
from pathlib import Path


def score_selection(changes):
    total = sum(len(row["failed"]) for row in changes)
    print(f"Test selection over {len(changes)} changes")
    for method in ("codegraph", "synapse", "union"):
        hits = extras = exact = 0
        for row in changes:
            failed = set(row["failed"])
            selected = (set(row["codegraph"]) | set(row["synapse"])
                        if method == "union" else set(row[method]))
            hits += len(failed & selected)
            extras += len(selected - failed)
            exact += selected == failed
        print(f"  {method:10} {hits}/{total} hits, {total - hits} missed, "
              f"{extras} extra, {exact}/{len(changes)} exact")


def score_retrieval(questions):
    print("First result matches the current decision")
    for kind in ("scope", "key", "paraphrase", "all"):
        group = [row for row in questions if kind == "all" or row["kind"] == kind]
        scores = []
        for method in ("synapse", "mem0"):
            hits = sum(row[method] == row["target"] for row in group)
            scores.append(f"{method} {hits}/{len(group)}")
        print(f"  {kind:12} {', '.join(scores)}")


def main():
    path = Path(__file__).with_name("long_task.jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    changes = [row for row in rows if "case" in row]
    questions = [row for row in rows if "question" in row]
    for group, key, count in ((changes, "case", 10), (questions, "question", 8)):
        first = {row[key] for row in group if row["step"] == 20}
        expected = {(step, item) for step in (20, 40, 60) for item in first}
        actual = {(row["step"], row[key]) for row in group}
        if len(first) != count or actual != expected or len(group) != len(expected):
            raise ValueError(f"Missing, inconsistent or duplicate {key} observations")
    score_selection(changes)
    score_retrieval(questions)


if __name__ == "__main__":
    main()
