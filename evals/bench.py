"""Offline comparison on the fixed Ledger decisions and queries."""

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "synapse-graph-memory"
PROJECT = SKILL / "examples/ledger"
sys.path.insert(0, str(SKILL / "scripts"))
from recall import retrieve


MODES = {
    "no-graph": (False, False),
    "applies-to-only": (True, False),
    "supersedes-only": (False, True),
    "mvg": (True, True),
}
SCOPE = ("docs", "src")
LIMIT, BUDGET, RUNS = 3, 450, 5
# A raw search hit counts as a decision only if it includes an actual rule.
EVIDENCE = {
    "Round once after summing refund lines.": "rec_rounding",
    "Seal each batch at 23:00 UTC.": "rec_cutoff",
    "Set LEGACY_REPLAY_QUOTA to 2": "rec_retry_v1",
    "Delay transient connector failures": "rec_retry_v2",
    "A durable worker owns subsequent attempts.": "rec_retry_v3",
}


def native(task, rg):
    query = task.get("query", "")
    needles = ([query] if query else []) + [Path(path).stem for path in task.get("paths", ())]
    if rg:
        args = ["--no-config", "--sort", "path", "--color", "never", "--with-filename",
                "--line-number", "--no-heading", "--fixed-strings", "--ignore-case"]
        for needle in needles:
            args.extend(("-e", needle))
        args.extend(("--", *SCOPE))
        run = subprocess.run([rg, *args], cwd=PROJECT, capture_output=True)
        if run.returncode not in (0, 1):
            raise RuntimeError(run.stderr.decode("utf-8", "replace"))
        output = run.stdout
        command = ["rg", *args]
    else:
        rows = []
        folded = [needle.casefold() for needle in needles]
        for scope in SCOPE:
            for path in sorted((PROJECT / scope).rglob("*")):
                if not path.is_file():
                    continue
                for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    if any(needle in text.casefold() for needle in folded):
                        rows.append(f"{path.relative_to(PROJECT).as_posix()}:{line}:{text}\n")
        output = "".join(rows).encode("utf-8")
        command = ["stdlib-literal-search", *needles, "--", *SCOPE]
    matches = output.decode("utf-8").splitlines()
    ids = dict.fromkeys(record_id for line in matches for phrase, record_id in EVIDENCE.items()
                       if phrase.casefold() in line.casefold())
    return [{"id": record_id} for record_id in list(ids)[:LIMIT]], len(output), {
        "command": command, "matches": matches,
    }


def graph(task, mode):
    applies, supersedes = MODES[mode]
    output = retrieve(PROJECT, task.get("paths", []), task.get("query", ""), task["as_of"],
                      LIMIT, BUDGET, use_applies=applies, use_supersedes=supersedes)
    return [json.loads(line) for line in output.splitlines()], len(output), {}


def run_task(fn):
    times = []
    for _ in range(RUNS):
        start = time.perf_counter_ns()
        rows, size, detail = fn()
        times.append((time.perf_counter_ns() - start) / 1_000_000)
    return rows, size, detail, times


def report(tasks, mode, rg):
    hidden_hits = hidden_total = true = returned = empty_errors = empty = stale = total_bytes = 0
    samples = []
    for task in tasks:
        run = (lambda: native(task, rg)) if mode == "native" else (lambda: graph(task, mode))
        rows, size, detail, times = run_task(run)
        active = [row["id"] for row in rows if row.get("kind") != "expired_notice"]
        notices = [row["id"] for row in rows if row.get("kind") == "expired_notice"]
        actual, expected, hidden = set(active), set(task["active"]), set(task.get("hidden", ()))
        hidden_hits += len(actual & hidden)
        hidden_total += len(hidden)
        true += len(actual & expected)
        returned += len(active)
        if not expected:
            empty += 1
            empty_errors += bool(active)
        obsolete = sorted(actual & set(task.get("obsolete", ())))
        stale += len(obsolete)
        total_bytes += size
        samples.extend(times)
        print(json.dumps({"mode": mode, "task": task["id"], "active": active, "notices": notices,
                          "obsolete_as_active": obsolete, "bytes": size, **detail}))
        if mode == "mvg" and (actual != expected or set(notices) != set(task.get("notices", ()))):
            raise ValueError(f"MVG differs from the expected results for {task['id']}")
    samples.sort()
    summary = {
        "mode": mode,
        "hidden_recall_at_3": hidden_hits / hidden_total,
        "active_precision_at_3": true / returned if returned else None,
        "empty_false_positive_rate": empty_errors / empty,
        "obsolete_as_active": stale,
        "output_bytes": total_bytes,
        "p95_ms": round(samples[math.ceil(0.95 * len(samples)) - 1], 3),
    }
    print(json.dumps({"summary": summary}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", choices=("auto", "stdlib"), default="auto")
    args = parser.parse_args()
    rg = shutil.which("rg") if args.native == "auto" else None
    tasks = [json.loads(line) for line in Path(__file__).with_name("tasks.jsonl")
             .read_text(encoding="utf-8").splitlines()]
    print(json.dumps({"native": "rg" if rg else "stdlib literal search", "runs_per_task": RUNS,
                      "graph_jsonl_byte_limit": BUDGET}))
    for mode in ("native", *MODES):
        report(tasks, mode, rg)


if __name__ == "__main__":
    main()
