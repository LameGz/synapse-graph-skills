"""Trace a working change to the current policy and its verification gaps."""

from collections import defaultdict

from changes import candidates, normalize
from model import SYMBOL, applies, evidence_path, local_file, section_values
from store import load, path_matches, read_source, require_clean, topology
from verification import reconcile


def allowed_symbols(records, chain, path, symbols):
    """Only the latest restriction overlapping this path may narrow inherited hits."""
    for key in reversed(chain):
        data = records[key].data
        if data.get("symbols") and path_matches(applies(data["applies_to"][0]), path):
            return symbols.intersection(data["symbols"])
    return symbols


def traces(records, successors, paths, symbols):
    """Yield each scope binding and the individual queried symbols it still covers."""
    paths = set(paths)
    symbols = set(symbols)
    for record in sorted(records.values(), key=lambda r: r.id):
        if not record.published:
            continue
        hits = []
        narrowed = sorted(set(record.data.get("symbols", [])))
        for pattern in dict.fromkeys(map(applies, record.data["applies_to"])):
            if SYMBOL.fullmatch(pattern):
                if pattern in symbols:
                    hits.append(dict(symbol=pattern))
            else:
                if "*" in pattern or pattern.endswith("/"):
                    matched = sorted(path for path in paths if path_matches(pattern, path))
                else:
                    matched = [pattern] if pattern in paths else []
                hits.extend(dict(path=path, pattern=pattern) for path in matched)
        if not hits:
            continue
        chain = [record.id]
        while chain[-1] in successors:
            chain.append(successors[chain[-1]])
        allowed = symbols
        if len(paths) == 1 and symbols:
            allowed = allowed_symbols(records, chain, next(iter(paths)), symbols)
            if not allowed:
                continue
        for hit in hits:
            if "symbol" in hit:
                if hit["symbol"] not in allowed:
                    continue
                covered = {hit["symbol"]}
            else:
                covered = allowed.intersection(narrowed)
                if narrowed:
                    if len(paths) == 1 and symbols and not covered:
                        continue
                    hit["symbols"] = narrowed
            yield dict(hit, chain=chain), covered


def impact(project, paths, symbols, as_of, *, base=None, history=0, receipt=None):
    paths, symbols, gaps = normalize(project, paths, symbols, base)
    records, issues = load(project)
    successors, graph_issues = topology(records)
    require_clean(issues + graph_issues)
    matches = defaultdict(list)
    covered_paths, covered_symbols = set(), set()
    for match, covered in traces(records, successors, paths, symbols):
        if "path" in match:
            covered_paths.add(match["path"])
        covered_symbols.update(covered)
        matches[match["chain"][-1]].append(match)

    gaps.extend(dict(code="unmapped_path", path=p) for p in paths if p not in covered_paths)
    if not paths and symbols:
        gaps.append(dict(code="source_unbound", reason="Supply changed paths to bind results to source files."))
    if len(paths) > 1 and symbols:
        gaps.append(dict(code="ambiguous_symbols", reason="Use one file per query to narrow by symbol."))
    gaps.extend(dict(code="unmapped_symbol", symbol=s) for s in symbols if s not in covered_symbols)
    decisions = []
    for key, links in sorted(matches.items()):
        record = records[key]
        if record.expired(as_of):
            gaps.append(dict(code="expired", decision=key, matches=links,
                             valid_until=record.data.get("valid_until")))
            continue
        content = dict(section_values(record.body))
        source, issue = read_source(project, record)
        if issue:
            gaps.append(dict(code=issue.code, decision=key, reason=issue.reason, matches=links))
            continue
        for value in record.data["evidence"]:
            path = evidence_path(value)
            if path and not local_file(project, path).is_file():
                gaps.append(dict(code="evidence_missing", decision=key, path=path))
        decisions.append(dict(id=key, title=record.data["title"], rule=source or content["Rule"],
                              verify=content.get("Verify"), evidence=record.data["evidence"],
                              source_doc=record.data.get("source_doc"),
                              symbols=sorted(set(record.data.get("symbols", []))),
                              matches=links, verified_by=record.data.get("verified_by", [])))
    plan = dict(version=1, as_of=as_of, paths=paths, symbols=symbols, decisions=decisions,
                candidates=candidates(project, paths, history), gaps=gaps, ci_policy="keep_full_suite")
    return reconcile(project, plan, receipt)


def explain(plan):
    lines = [f"Impact: {plan['state']}  |  plan {plan['plan_id']}", "Keep full CI enabled."]
    for row in plan["decisions"]:
        lines.append(f"\n{row['id']} — {row['title']}")
        for match in row["matches"]:
            origin = match.get("path", match.get("symbol"))
            lines.append("  " + " -> ".join([origin, *match["chain"]]))
        lines.append("  Rule: " + row["rule"])
        if row["verify"]:
            lines.append("  Verify: " + row["verify"])
        lines.append("  Evidence: " + ", ".join(row["evidence"]))
    for item in plan["checks"]:
        lines.append(f"\n{item['id']} ({', '.join(item['decisions'])}) — {item['scenario']}")
        lines.append("  " + item.get("test", "manual check"))
        for result in item["results"]:
            lines.append(f"  {result['environment']}: {result['status']} {result.get('evidence', '')}".rstrip())
    for hint in plan["candidates"]:
        lines.append(f"Candidate only ({hint['basis']}): {hint['test']} <- {hint['source']}")
    for gap in plan["gaps"]:
        details = [str(value) for field, value in gap.items()
                   if field not in ("code", "matches") and value is not None]
        lines.append(f"Gap: {gap['code']} " + " ".join(details))
    return "\n".join(lines) + "\n"
