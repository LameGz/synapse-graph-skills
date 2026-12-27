"""Recompute the published scores from saved observations without running the tools."""

import json
from pathlib import Path

STEPS = (20, 40, 60)
KINDS = ("scope", "key", "paraphrase")
CHANGE_FIELDS = {"step", "case", "failed", "codegraph", "synapse"}
QUESTION_FIELDS = {"step", "kind", "question", "target", "synapse", "mem0"}


def unique_strings(value, label):
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f"{label} must be a list of nonempty strings")
    if len(set(value)) != len(value):
        raise ValueError(f"{label} contains duplicate entries")
    return value


def validate_rows(rows):
    changes, questions = [], []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or row.get("step") not in STEPS:
            raise ValueError(f"row {index}: invalid object or step")
        keys = set(row)
        if keys == CHANGE_FIELDS:
            if not isinstance(row["case"], str) or not row["case"].strip():
                raise ValueError(f"row {index}: invalid case name")
            for field in ("failed", "codegraph", "synapse"):
                unique_strings(row[field], f"row {index}.{field}")
            changes.append(row)
        elif keys == QUESTION_FIELDS:
            if row["kind"] not in KINDS:
                raise ValueError(f"row {index}: unknown kind {row['kind']!r}")
            for field in ("question", "target"):
                if not isinstance(row[field], str) or not row[field].strip():
                    raise ValueError(f"row {index}: invalid {field}")
            for field in ("synapse", "mem0"):
                value = row[field]
                if value is not None and (not isinstance(value, str) or not value.strip()):
                    raise ValueError(f"row {index}: invalid {field}")
            questions.append(row)
        else:
            raise ValueError(f"row {index}: unexpected field set {sorted(keys)}")
    for group, key, count in ((changes, "case", 10), (questions, "question", 8)):
        first = {row[key] for row in group if row["step"] == STEPS[0]}
        expected = {(step, item) for step in STEPS for item in first}
        actual = {(row["step"], row[key]) for row in group}
        if len(first) != count or actual != expected or len(group) != len(expected):
            raise ValueError(f"Missing, inconsistent or duplicate {key} observations")
    kind_by_q = {}
    for row in questions:
        prev = kind_by_q.setdefault(row["question"], row["kind"])
        if prev != row["kind"]:
            raise ValueError(f"Inconsistent kind for question {row['question']!r}")
    return changes, questions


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
    for kind in (*KINDS, "all"):
        group = [row for row in questions if kind == "all" or row["kind"] == kind]
        scores = []
        for method in ("synapse", "mem0"):
            hits = sum(row[method] == row["target"] for row in group)
            scores.append(f"{method} {hits}/{len(group)}")
        print(f"  {kind:12} {', '.join(scores)}")


def main():
    path = Path(__file__).with_name("long_task.jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    changes, questions = validate_rows(rows)
    score_selection(changes)
    score_retrieval(questions)


if __name__ == "__main__":
    main()
