"""Load, validate and atomically update a project's record graph."""

import errno
import os
import re
import tempfile
import time
from collections import defaultdict
from contextlib import contextmanager
from functools import cache
from pathlib import Path

from model import ID, SYMBOL, Invalid, Issue, Record, applies, evidence_path, local_file
from model import parse, serialize, source_rule, utc_today, validate


RECORDS = Path(".synapse/records")


def load(project):
    records, issues = {}, []
    directory = project / RECORDS
    if not directory.exists():
        return records, issues
    try:
        entries = sorted(directory.iterdir())
    except OSError as error:
        return records, [Issue(RECORDS.as_posix(), 1, "format", str(error))]
    for entry in entries:
        if not entry.name.endswith(".md"):
            continue
        path = entry.relative_to(project).as_posix()
        try:
            record = parse(entry.read_bytes().decode("utf-8"), path)
        except Invalid as error:
            issues.append(error.issue)
            continue
        except UnicodeDecodeError as error:
            line = error.object[:error.start].count(b"\n") + 1
            issues.append(Issue(path, line, "format", str(error)))
            continue
        except OSError as error:
            issues.append(Issue(path, 1, "format", str(error)))
            continue
        if entry.name != f"{record.id}.md":
            issues.append(record.issue("filename_mismatch", f"expected {record.id}.md"))
        if record.id in records:
            other = records[record.id]
            issues.append(record.issue("duplicate_id", f"{record.id} also appears in {other.path}"))
            if entry.name == f"{record.id}.md":
                records[record.id] = record
        else:
            records[record.id] = record
    return records, issues


def cycles(records, edges):
    visited, pending = set(), set()
    for root in records:
        if root in visited:
            continue
        pending.add(root)
        stack = [(root, iter(edges[root]))]
        while stack:
            node, neighbors = stack[-1]
            target = next(neighbors, None)
            if target is None:
                stack.pop()
                pending.remove(node)
                visited.add(node)
            elif target in pending:
                yield records[node].issue("supersedes_cycle", f"edge to {target} closes a cycle", "supersedes")
            elif target not in visited:
                pending.add(target)
                stack.append((target, iter(edges[target])))


def topology(records):
    edges, followers, issues = defaultdict(list), defaultdict(list), []
    for record in records.values():
        for target in dict.fromkeys(record.data["supersedes"]):
            if target not in records:
                issues.append(record.issue("supersedes_missing", f"unknown target {target}", "supersedes"))
                continue
            edges[record.id].append(target)
            if record.published:
                if records[target].published:
                    followers[target].append(record.id)
                else:
                    issues.append(record.issue("supersedes_draft", f"cannot supersede draft {target}", "supersedes"))
    successors = {}
    for target, ids in followers.items():
        if len(ids) == 1:
            successors[target] = ids[0]
        else:
            for record_id in ids:
                message = f"{target} has published successors {', '.join(sorted(ids))}"
                issues.append(records[record_id].issue("supersedes_fork", message, "supersedes"))
    issues.extend(cycles(records, edges))
    return successors, issues


def require_clean(issues):
    if issues:
        raise ValueError("\n".join(str(issue) for issue in sorted(issues)))


@contextmanager
def project_lock(project):
    path = project / ".synapse/.lock"
    path.parent.mkdir(exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            while True:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    time.sleep(0.02)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
        # Closing the handle releases the lock on both platforms.
        yield


def atomic_write(path, content):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent,
                                         suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(content)
            handle.flush()
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def remember(project, fields, body, replace=False):
    record_id = fields.get("id")
    if not isinstance(record_id, str) or not ID.fullmatch(record_id):
        raise ValueError("remember requires a valid rec_ ID")
    with project_lock(project):
        records, issues = load(project)
        require_clean(issues)
        old = records.get(record_id)
        if old is not None and not replace:
            raise ValueError(f"{record_id} already exists (use --replace)")
        relpath = (RECORDS / f"{record_id}.md").as_posix()
        today = utc_today()
        data = dict(fields, created=old.data["created"] if old else today,
                    updated=old.data["updated"] if old else today)
        candidate = validate(Record(data, body, relpath, {}))
        if old and old.published:
            if not candidate.published or set(old.data["supersedes"]) - set(data["supersedes"]):
                raise ValueError(f"{record_id}: a published record cannot return to draft or remove supersedes edges")
        records[record_id] = candidate
        _, issues = topology(records)
        _, issue = read_source(project, candidate)
        if issue:
            issues.append(issue)
        require_clean(issues)
        if old and old.data == data and old.body == body:
            return
        data["updated"] = today
        path = project / relpath
        path.parent.mkdir(exist_ok=True)
        atomic_write(path, serialize(candidate))


def read_source(project, record):
    if "source_doc" not in record.data:
        return None, None
    try:
        return source_rule(project, record.data["source_doc"]), None
    except (OSError, ValueError) as error:
        return None, record.issue("source_doc_invalid", str(error), "source_doc")


@cache
def path_parts(pattern):
    if pattern.endswith("/"):
        pattern += "**/*"
    return tuple(None if part == "**" else re.compile(re.escape(part).replace(r"\*", "[^/]*"))
                 for part in pattern.split("/"))


def path_matches(pattern, path):
    if path.endswith("/"):
        return False
    parts = path.split("/")
    reachable = {0}
    for expression in path_parts(pattern):
        if expression is None:
            reachable = set(range(min(reachable), len(parts) + 1))
        else:
            reachable = {i + 1 for i in reachable if i < len(parts) and expression.fullmatch(parts[i])}
        if not reachable:
            return False
    return len(parts) in reachable


def project_files(project):
    for directory, subdirs, files in os.walk(project):
        subdirs[:] = sorted(set(subdirs) - {".git", ".synapse"})
        for file in sorted(set(files) - {".git", ".synapse"}):
            yield (Path(directory) / file).relative_to(project).as_posix()


def check(project, as_of):
    records, issues = load(project)
    successors, graph_issues = topology(records)
    issues.extend(graph_issues)
    files = None
    for record in records.values():
        _, issue = read_source(project, record)
        if issue:
            issues.append(issue)
        for item in record.data["evidence"]:
            try:
                path = evidence_path(item)
                if path is not None and not local_file(project, path).is_file():
                    raise ValueError("file is missing")
            except (OSError, ValueError) as error:
                issues.append(record.issue("evidence_missing", f"{item!r}: {error}", "evidence"))
        if record.id in successors or record.data["status"] != "active":
            continue
        if record.expired(as_of):
            issues.append(record.issue("active_overdue", "active terminal is beyond valid_until", "valid_until"))
            continue
        for item in record.data["applies_to"]:
            if SYMBOL.fullmatch(item):
                continue
            if files is None:
                files = tuple(project_files(project))
            if not any(path_matches(applies(item), path) for path in files):
                issues.append(record.issue("applies_to_unmatched", f"no project file matches {item!r}", "applies_to"))
    return sorted(issues)
