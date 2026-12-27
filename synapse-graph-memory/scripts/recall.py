"""Shared lexical retrieval, optional graph edges, and bounded JSONL output."""

import json
import re
from dataclasses import dataclass, field

from model import SYMBOL, applies, relative, section_values
from store import excludes_chain_symbol, excludes_current_symbol, load, path_matches, read_source
from store import require_clean, topology


HAN = r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]"
RUN = re.compile(r"[\w./:-]+")
NON_HAN_WORD = re.compile(r"[^\W_\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]+")
HAN_RUN = re.compile(rf"{HAN}+")
SYMBOL_TOKEN = re.compile(rf"(?<![\w.:/\\-]){SYMBOL.pattern}(?![\w:/\\-]|[.][\w])", re.ASCII)


def words(text):
    result = set()
    for match in RUN.finditer(text.lower().replace("\\", "/")):
        token = match[0].removeprefix("./").strip(".:-/")
        if not token:
            continue
        if any(sep in token for sep in "/.:-"):
            result.add(token)
        result.update(re.findall(r"[a-z0-9_]+", token))
        result.update(re.findall(r"[a-z0-9]+", token))
        result.update(NON_HAN_WORD.findall(token))
    for match in HAN_RUN.finditer(text):
        token = match[0]
        result.update((token,) if len(token) == 1 else
                      (left + right for left, right in zip(token, token[1:])))
    return result


@dataclass
class Hit:
    record: object
    score: int = 0
    path_hit: bool = False
    redirected_from: set = field(default_factory=set)

    @property
    def id(self):
        return self.record.id

    def result(self, content, as_of, include_verify):
        data = self.record.data
        row = {"id": self.id, "title": data["title"]}
        if self.record.expired(as_of):
            row["kind"] = "expired_notice"
            if data["status"] == "expired":
                row["status"] = "expired"
            else:
                row["valid_until"] = data["valid_until"]
        else:
            via = []
            if self.path_hit:
                via.append("applies_to")
            if self.score:
                via.append("lexical")
            row.update(matched_via=via, rule=content["Rule"], evidence=data["evidence"])
            if "Why" in content:
                row["why"] = content["Why"]
            if include_verify:
                if "Verify" in content:
                    row["verify"] = content["Verify"]
                if data.get("verified_by"):
                    row["verified_by"] = data["verified_by"]
        if self.redirected_from:
            row["redirected_from"] = sorted(self.redirected_from)
        return row


def matches_scope(record, paths, symbols, current=None, *, records=None, chain=None):
    filters = record.data.get("symbols", [])
    for target in record.data["applies_to"]:
        if SYMBOL.fullmatch(target):
            if target in symbols:
                return True
        elif (len(paths) > 1 or not filters or not symbols or symbols.intersection(filters)) and any(
                path_matches(applies(target), path) and (
                    len(paths) > 1
                    or (records is not None and chain is not None
                        and not excludes_chain_symbol(records, chain, path, symbols))
                    or (records is None and (current is None or not excludes_current_symbol(current, path, symbols)))
                )
                for path in paths):
            return True
    return False


def chain_ids(record_id, successors):
    chain = [record_id]
    while chain[-1] in successors:
        chain.append(successors[chain[-1]])
    return chain


def collect(project, paths, query, as_of, use_applies, use_supersedes, include_verify=False):
    normalized = []
    for path in paths:
        value = relative(path)
        if value.endswith("/"):
            raise ValueError(f"expected a file path: {path!r}")
        normalized.append(value)
    paths = list(dict.fromkeys(normalized))
    query_terms = words(query)
    terms = query_terms | words(" ".join(paths))
    symbols = set(SYMBOL_TOKEN.findall(query))
    records, issues = load(project)
    successors, graph_issues = topology(records)
    issues.extend(graph_issues)
    rules = {}
    for record in records.values():
        if not record.published:
            continue
        rule, issue = read_source(project, record)
        if issue:
            issues.append(issue)
        if rule is not None:
            rules[record.id] = rule
    require_clean(issues)
    contents, hits = {}, {}
    for record in records.values():
        if not record.published:
            continue
        content = dict(section_values(record.body))
        if record.id in rules:
            content["Rule"] = rules[record.id]
        contents[record.id] = content
        if not use_supersedes and record.expired(as_of):
            continue
        chain = chain_ids(record.id, successors) if use_supersedes else [record.id]
        end = chain[-1]
        scope = use_applies and matches_scope(record, paths, symbols, records[end], records=records, chain=chain)
        prose = " ".join(content.values())
        text = " ".join([record.data["title"], *record.data["tags"], prose])
        excluded = (use_applies and len(paths) == 1 and bool(symbols)
                    and excludes_chain_symbol(records, chain, paths[0], symbols))
        active_terms = query_terms if excluded else terms
        score = len(active_terms & words(text))
        if not (score or scope):
            continue
        hit = hits.setdefault(end, Hit(records[end]))
        hit.score = max(hit.score, score)
        hit.path_hit |= scope
        if end != record.id:
            hit.redirected_from.add(record.id)
    ordered = sorted(hits.values(), key=lambda hit: (hit.record.expired(as_of), not hit.path_hit,
                                                    -hit.score, hit.id))
    return (hit.result(contents[hit.id], as_of, include_verify) for hit in ordered)


def encode(row):
    return (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def pack(rows, limit, budget):
    lines = []
    for row in rows:
        if len(lines) == limit or not budget:
            break
        line = encode(row)
        if len(line) > budget and "why" in row:
            row = dict(row)
            del row["why"]
            line = encode(row)
        if len(line) > budget and len(row.get("evidence", ())) > 1:
            line = encode(dict(row, evidence=row["evidence"][:1]))
        if len(line) <= budget:
            lines.append(line)
            budget -= len(line)
    return b"".join(lines)


def retrieve(project, paths, query, as_of, limit=3, budget=450, *, use_applies=True,
             use_supersedes=True, include_verify=False):
    return pack(collect(project, paths, query, as_of, use_applies, use_supersedes, include_verify),
                limit, budget)
