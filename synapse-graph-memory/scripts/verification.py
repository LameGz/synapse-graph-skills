"""Declarative project checks and external attestations. No test commands run here."""

import hashlib
import json
import re
from collections import defaultdict

import model
from model import Issue, evidence_path, local_file, relative


CATALOG = ".synapse/checks.json"
ENV = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*")


def unique_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON field {key!r}")
        data[key] = value
    return data


def objects(data, key, fields):
    if (not isinstance(data, dict) or set(data) != fields
            or type(data.get("version")) is not int or data["version"] != 1
            or not isinstance(data.get(key), list)
            or not all(isinstance(obj, dict) for obj in data[key])):
        raise ValueError(f"expected version 1 {key} document with fields {sorted(fields)}")
    return data[key]


def label(value):
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def catalog(project):
    from store import open_storage, plain_entry  # store imports the catalog validators

    path = project / CATALOG
    if not plain_entry(path.parent, directory=True) or not plain_entry(path):
        return {}
    with open(path, encoding="utf-8-sig", opener=open_storage) as handle:
        data = json.load(handle, object_pairs_hook=unique_keys)
    checks = {}
    for item in objects(data, "checks", {"version", "checks"}):
        key = item.get("id")
        envs = item.get("environments")
        if (not label(key) or not model.CHECK_ID.fullmatch(key) or key in checks
                or not label(item.get("scenario")) or not isinstance(envs, list) or not envs
                or not all(label(e) and ENV.fullmatch(e) for e in envs) or len(envs) != len(set(envs))
                or item.keys() - {"id", "scenario", "test", "environments"}):
            raise ValueError(f"{CATALOG}: invalid or duplicate check {key!r}")
        if "test" in item:
            test = item["test"]
            if not label(test) or not all(label(part) for part in test.split("::")):
                raise ValueError(f"{key}: expected a test file with optional ::selector")
            local_file(project, test_path(item))
        checks[key] = item
    return checks


def test_path(item):
    return relative(item["test"].split("::", 1)[0])


def validate_links(project, record):
    """Only a verified declaration may become part of an active publication."""
    keys = record.data.get("verified_by", [])
    if not keys or record.data["status"] != "active":
        return
    items = catalog(project)
    for key in keys:
        if key not in items:
            raise ValueError(f"unknown_check: {key}")
        item = items[key]
        if "test" in item and not local_file(project, test_path(item)).is_file():
            raise ValueError(f"test_missing: {key}: {test_path(item)}")


def catalog_issues(project, records, successors):
    try:
        items = catalog(project)
    except (ValueError, OSError) as exc:
        return [Issue(CATALOG, 1, "catalog_invalid", str(exc))]
    issues = []
    for key, item in items.items():
        if "test" in item and not local_file(project, test_path(item)).is_file():
            issues.append(Issue(CATALOG, 1, "test_missing", f"{key}: {test_path(item)}"))
    for record in records.values():
        if record.data["status"] == "active" and record.id not in successors:
            for key in record.data.get("verified_by", []):
                if key not in items:
                    issues.append(record.issue("unknown_check", key, "verified_by"))
    return issues


def plan_checks(project, decisions, gaps):
    items = catalog(project)
    references = defaultdict(list)
    for row in decisions:
        if not row["verified_by"]:
            gaps.append(dict(code="unmapped_decision", decision=row["id"]))
        for key in row["verified_by"]:
            references[key].append(row["id"])
    selected = []
    for key, ids in sorted(references.items()):
        if key not in items:
            gaps.append(dict(code="unknown_check", check=key, decisions=ids))
            continue
        item = items[key]
        if "test" in item and not local_file(project, test_path(item)).is_file():
            gaps.append(dict(code="test_missing", check=key, test=item["test"]))
        selected.append(dict(item, decisions=ids, kind="test" if "test" in item else "manual"))
    return selected


def fingerprint(project, plan):
    """Bind to selected scopes, Git gaps and authoritative files, excluding weak hints."""
    files = set(plan["paths"])
    for row in plan["decisions"]:
        files.update(p for item in row["evidence"] if (p := evidence_path(item)))
        if row.get("source_doc"):
            files.add(model.doc_pointer(row["source_doc"])[0])
    files.update(test_path(c) for c in plan["checks"] if "test" in c)
    signatures = {}
    for name in sorted(files):
        file = local_file(project, name)
        if not file.is_file():
            signatures[name] = None
            continue
        h = hashlib.sha256()
        with file.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 256), b""):
                h.update(block)
        signatures[name] = h.hexdigest()
    inputs = {k: v for k, v in plan.items() if k != "candidates"}
    raw = json.dumps([inputs, signatures], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def outcomes(plan, receipt):
    expected = {(c["id"], env) for c in plan["checks"] for env in c["environments"]}
    observed = {}
    rows = objects(receipt, "results", {"version", "plan_id", "results"})
    if not label(receipt["plan_id"]):
        raise ValueError("results require a plan_id")
    stale = receipt["plan_id"] != plan["plan_id"]
    for row in rows:
        key = row.get("check"), row.get("environment")
        if (not all(label(v) for v in key) or not model.CHECK_ID.fullmatch(key[0]) or not ENV.fullmatch(key[1])
                or key in observed or (not stale and key not in expected)
                or row.keys() - {"check", "environment", "status", "evidence"}
                or row.get("status") not in ("passed", "failed", "skipped")
                or (("evidence" in row or row["status"] == "passed") and not label(row.get("evidence")))):
            raise ValueError(f"invalid, duplicate or unrelated result {key!r}")
        observed[key] = row
    if stale:
        plan["gaps"].append(dict(code="stale_results"))
    if stale or (not plan["paths"] and plan["symbols"]):
        return {}
    return observed


def reconcile(project, plan, receipt):
    plan["checks"] = plan_checks(project, plan["decisions"], plan["gaps"])
    plan["plan_id"] = fingerprint(project, plan)
    observed = outcomes(plan, receipt) if receipt is not None else {}
    for item in plan["checks"]:
        results = []
        for env in item["environments"]:
            row = observed.get((item["id"], env), dict(check=item["id"], environment=env, status="missing"))
            results.append(row)
            if row["status"] != "passed":
                plan["gaps"].append(dict(code=row["status"], check=item["id"], environment=env))
        item["results"] = results
    if plan["gaps"]:
        plan["state"] = "open"
    else:
        plan["state"] = "reported_pass" if plan["paths"] or plan["symbols"] else "no_changes"
    return plan
