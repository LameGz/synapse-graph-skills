"""Build the optional README illustrations. The Synapse runtime never imports this file."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "synapse-graph-memory/scripts/synapse.py"
OUT = ROOT / "docs/assets"


def installation_example():
    """Use the actual plan with a clearly labelled, simulated Windows skip."""
    args = [sys.executable, "-B", str(CLI), "impact", "--paths",
            "adapters/install_adapter.py", "--as-of", "2026-12-12"]
    plan = json.loads(subprocess.check_output(args, cwd=ROOT))
    links = {c["id"]: set(c["decisions"]) for c in plan["checks"]}
    if links != {"host_paths": {"rec_paths"}, "archive": {"rec_distribution"},
                 "unpacked": {"rec_distribution", "rec_paths"}}:
        raise ValueError("Update the decision links in readme.html")
    reports = [{"check": check["id"], "environment": env, "evidence": "simulation",
                "status": "skipped" if (check["id"], env) == ("host_paths", "windows") else "passed"}
               for check in plan["checks"] for env in check["environments"]]
    payload = {"version": 1, "plan_id": plan["plan_id"], "results": reports}
    result = json.loads(subprocess.check_output(
        [*args, "--results", "-"], input=json.dumps(payload).encode(), cwd=ROOT))
    if result["state"] != "open" or len(reports) != 7 or result["gaps"] != [
        {"code": "skipped", "check": "host_paths", "environment": "windows"}
    ]:
        raise ValueError("Review the simulated installer example")
    return {c["id"]: {r["environment"]: r["status"] for r in c["results"]}
            for c in result["checks"]}


def scores():
    data = (ROOT / "evals/long_task.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in data.splitlines()]
    changes = [r for r in rows if "case" in r]
    total = sum(len(r["failed"]) for r in changes)
    selection = {}
    for method in ("codegraph", "synapse", "union"):
        hits = 0
        for row in changes:
            tests = row["codegraph"] + row["synapse"] if method == "union" else row[method]
            hits += len(set(tests).intersection(row["failed"]))
        selection[method] = [hits, total]
    if selection["union"][0] - selection["codegraph"][0] != 6:
        raise ValueError("Review the benchmark caption")
    retrieval = {}
    for kind in ("scope", "key", "paraphrase", "all"):
        group = [r for r in rows if "kind" in r and kind in (r["kind"], "all")]
        retrieval[kind] = [[sum(r[m] == r["target"] for r in group), len(group)]
                           for m in ("synapse", "mem0")]
    return selection, retrieval


FILL = """({lang, checks, selection, retrieval}) => {
    document.documentElement.lang = lang;
    if (lang === "en") {
        for (const el of document.querySelectorAll("[data-en]")) el.textContent = el.dataset.en;
    }
    for (const row of document.querySelectorAll("[data-check]")) {
        for (const env of ["linux", "macos", "windows"]) {
            const status = checks[row.dataset.check][env] || "na";
            const mark = document.createElement("span");
            mark.className = "state " + status;
            mark.textContent = {passed: "✓", skipped: lang === "en" ? "Skipped" : "跳过", na: "—"}[status];
            row.append(mark);
        }
    }
    for (const el of document.querySelectorAll("[data-score]")) {
        const [hits, total] = selection[el.dataset.score];
        el.textContent = hits + " / " + total;
        const bar = el.parentElement.nextElementSibling;
        for (let i = 0; i < total; i++) {
            const cell = document.createElement("i");
            if (i < hits) cell.className = "hit";
            bar.append(cell);
        }
    }
    for (const row of document.querySelectorAll("[data-kind]")) {
        for (const pair of retrieval[row.dataset.kind]) row.insertCell().textContent = pair.join(" / ");
    }
}"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default=None, help="Use an installed browser such as msedge")
    args = parser.parse_args()
    html = Path(__file__).with_name("readme.html").read_text(encoding="utf-8")
    checks = installation_example()
    selection, retrieval = scores()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        page = browser.new_page(viewport={"width": 1280, "height": 1600},
                                device_scale_factor=2, offline=True)
        for lang, suffix in (("zh-CN", ""), ("en", ".en")):
            page.set_content(html)
            page.evaluate(FILL, dict(lang=lang, checks=checks, selection=selection, retrieval=retrieval))
            page.evaluate("document.fonts.ready")
            overflow = page.evaluate("""() => Array.from(document.querySelectorAll(
                '.hero, .block, .strip, header, .matrix, .retrieval, .scores, .check'
            )).filter(el => el.scrollWidth > el.clientWidth + 1 ||
                             el.scrollHeight > el.clientHeight + 1).map(el => el.innerText)""")
            if overflow:
                raise ValueError(f"Overflow in {lang}: {overflow}")
            for name in ("banner", "architecture", "benchmark"):
                output = OUT / f"{name}{suffix}.png"
                page.locator("#" + name).screenshot(path=output)
                print(output.relative_to(ROOT))
        browser.close()


if __name__ == "__main__":
    main()
