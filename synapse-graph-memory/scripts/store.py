"""Load, validate and atomically update a project's record graph."""

import errno
import os
import re
import stat
import sys
import tempfile
import time
from collections import defaultdict
from contextlib import contextmanager
from functools import cache
from pathlib import Path

from model import ID, SYMBOL, Invalid, Issue, Record, applies, doc_pointer, evidence_path, local_file
from model import parse, section_values, serialize, source_rule, utc_today, validate
from verification import catalog_issues, validate_links


RECORDS = Path(".synapse/records")
LOCK = RECORDS.parent / ".lock"
EXCLUDED = {".git", ".synapse"}


def linked(info):
    # Python 3.10 has no Path.is_junction(). Reject reparse points before descent.
    return stat.S_ISLNK(info.st_mode) or (
        os.name == "nt" and bool(info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def plain_entry(path, *, directory=False):
    """Return False for missing entries and refuse to follow storage aliases."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if linked(info) or not expected(info.st_mode):
        raise ValueError(f"expected a plain {'directory' if directory else 'file'} without links: {path}")
    return True


def validate_storage(project):
    """Validate each component in order and report whether records already exist."""
    if not plain_entry(project / RECORDS.parent, directory=True):
        return False
    plain_entry(project / LOCK)
    return plain_entry(project / RECORDS, directory=True)


def open_storage(name, flags):
    return os.open(name, flags | getattr(os, "O_NOFOLLOW", 0), 0o600)


def load(project):
    records, issues = {}, []
    directory = project / RECORDS
    try:
        if not validate_storage(project):
            return records, issues
        entries = sorted(directory.iterdir())
    except (OSError, ValueError) as error:
        return records, [Issue(RECORDS.as_posix(), 1, "format", str(error))]
    for entry in entries:
        if not entry.name.lower().endswith(".md"):
            continue
        path = entry.relative_to(project).as_posix()
        try:
            plain_entry(entry)
            with open(entry, "rb", opener=open_storage) as handle:
                record = parse(handle.read().decode("utf-8"), path)
        except Invalid as error:
            issues.append(error.issue)
            continue
        except UnicodeDecodeError as error:
            line = error.object[:error.start].count(b"\n") + 1
            issues.append(Issue(path, line, "format", str(error)))
            continue
        except (OSError, ValueError) as error:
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
    path = project / LOCK
    if not plain_entry(path.parent, directory=True):
        path.parent.mkdir(exist_ok=True)
    validate_storage(project)
    with open(path, "a+b", opener=open_storage) as handle:
        if os.name == "nt":
            import msvcrt

            deadline = time.monotonic() + 30.0
            while True:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    if time.monotonic() >= deadline:
                        raise TimeoutError("timed out waiting for .synapse/.lock") from error
                    time.sleep(0.02)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
        # Closing the handle releases the lock on both platforms.
        yield


def default_file_mode():
    mask = os.umask(0o022)
    os.umask(mask)
    return 0o666 & ~mask


def atomic_write(path, content, *, replace=False):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent,
                                         suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(content)
            handle.flush()
        if os.name != "nt":
            mode = stat.S_IMODE(path.lstat().st_mode) if replace and path.exists() else default_file_mode()
            os.chmod(temp, mode)
        if replace:
            os.replace(temp, path)
        elif os.name == "nt":
            os.rename(temp, path)  # Windows rename never overwrites.
        else:
            os.link(temp, path)  # Atomically create a name for the finished file.
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def merge_source_notes(old, candidate):
    """Merge a validated single-note edit without discarding its sibling."""
    changes = section_values(candidate.body)
    if len(changes) != 1:
        return
    notes = dict(section_values(old.body))
    notes.update(changes)
    if len(notes) == 2:
        candidate.body = f"\n## Why\n\n{notes['Why']}\n\n## Verify\n\n{notes['Verify']}\n"
        validate(candidate)
        if dict(section_values(candidate.body)) != notes:
            raise Invalid(candidate.issue("format", "an unclosed fence or comment hides a source note", "_body"))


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
        if old is None and replace:
            raise ValueError(f"{record_id} does not exist (cannot --replace)")
        relpath = (RECORDS / f"{record_id}.md").as_posix()
        path = project / relpath
        old_bytes = None
        if old is not None:
            plain_entry(path)
            with open(path, "rb", opener=open_storage) as handle:
                old_bytes = handle.read()
        today = utc_today()
        data = old.data.copy() if old else {"status": "active", "evidence": []}
        if old and old.published:
            # Published predecessor edges must be explicitly reaffirmed.
            data.pop("supersedes")
        if replace and "valid_until" in fields and fields["valid_until"] in ("", None):
            data.pop("valid_until", None)
            fields = {k: v for k, v in fields.items() if k != "valid_until"}
        data.update(fields, created=old.data["created"] if old else today,
                    updated=old.data["updated"] if old else today)
        # A complete inline replacement can retire an inherited ADR pointer.
        # Explicitly providing both sources is still a validation error.
        if "source_doc" in data and "source_doc" not in fields and "evidence" in fields and body:
            if [key for key, _ in section_values(body)] == ["Rule", "Why", "Verify"]:
                del data["source_doc"]
        pointer = data.get("source_doc")
        if old and not body and pointer == old.data.get("source_doc"):
            body = old.body
        if pointer and isinstance(data["evidence"], list):
            def norm_ev(item):
                try:
                    return "#".join(doc_pointer(item))
                except ValueError:
                    return item
            if norm_ev(pointer) not in {norm_ev(item) for item in data["evidence"]}:
                data["evidence"] = [*data["evidence"], pointer]
        candidate = validate(Record(data, body, relpath, {}))
        if old and pointer and pointer == old.data.get("source_doc") and body != old.body:
            merge_source_notes(old, candidate)
        if old and old.published:
            if not candidate.published or set(old.data["supersedes"]) - set(data["supersedes"]):
                raise ValueError(f"{record_id}: a published record cannot return to draft or remove supersedes edges")
        records[record_id] = candidate
        _, issues = topology(records)
        _, issue = read_source(project, candidate)
        if issue:
            issues.append(issue)
        if candidate.published:
            issues.extend(evidence_issues(project, candidate))
        require_clean(issues)
        validate_links(project, candidate)
        if old and old.data == data and old.body == candidate.body:
            return
        data["updated"] = max(today, data["created"], old.data["updated"] if old else today)
        content = serialize(candidate)
        if not validate_storage(project):
            path.parent.mkdir(exist_ok=True)
            plain_entry(path.parent, directory=True)
        if replace:
            if not plain_entry(path):
                raise ValueError(f"{record_id} disappeared before replacement")
            with open(path, "rb", opener=open_storage) as handle:
                if handle.read() != old_bytes:
                    raise ValueError(f"{record_id} changed during replacement")
        atomic_write(path, content, replace=replace)


def read_source(project, record):
    if "source_doc" not in record.data:
        return None, None
    try:
        return source_rule(project, record.data["source_doc"], record_path=project / record.path), None
    except (OSError, ValueError) as error:
        return None, record.issue("source_doc_invalid", str(error), "source_doc")


def evidence_issues(project, record):
    for item in record.data["evidence"]:
        try:
            path = evidence_path(item)
            if path is not None and not local_file(project, path).is_file():
                raise ValueError("file is missing")
        except (OSError, ValueError) as error:
            yield record.issue("evidence_missing", f"{item!r}: {error}", "evidence")


def segment_matches(pattern, text):
    if "*" not in pattern:
        return pattern == text
    pi = ti = match = 0
    star, plen, tlen = -1, len(pattern), len(text)
    while ti < tlen:
        if pi < plen and pattern[pi] == "*":
            star, match, pi = pi, ti, pi + 1
        elif pi < plen and pattern[pi] == text[ti]:
            pi, ti = pi + 1, ti + 1
        elif star != -1:
            match += 1
            pi, ti = star + 1, match
        else:
            return False
    return all(ch == "*" for ch in pattern[pi:])


@cache
def path_parts(pattern):
    if pattern.endswith("/"):
        pattern += "**/*"
    return tuple(None if part == "**" else part for part in pattern.split("/"))


def path_matches(pattern, path):
    if path.endswith("/"):
        return False
    parts = path.split("/")
    reachable = {0}
    for segment in path_parts(pattern):
        if segment is None:
            reachable = set(range(min(reachable), len(parts) + 1))
        else:
            reachable = {i + 1 for i in reachable if i < len(parts) and segment_matches(segment, parts[i])}
        if not reachable:
            return False
    return len(parts) in reachable


def excludes_current_symbol(current, path, symbols):
    """An inherited broad path cannot bypass today's symbol restriction on the same path."""
    filters = current.data.get("symbols", [])
    return bool(filters and symbols and not symbols.intersection(filters)
                and path_matches(applies(current.data["applies_to"][0]), path))


def excludes_chain_symbol(records, chain, path, symbols):
    """Apply the latest symbol restriction along a supersession chain on an overlapping path."""
    if not symbols:
        return False
    for record_id in reversed(chain):
        node = records[record_id]
        filters = node.data.get("symbols", [])
        if filters and path_matches(applies(node.data["applies_to"][0]), path):
            return not symbols.intersection(filters)
    return False


def project_files(project):
    pending = [project]
    while pending:
        directory = pending.pop()
        subdirs = []
        try:
            with os.scandir(directory) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    if entry.name in EXCLUDED or (os.name == "nt" and linked(entry.stat(follow_symlinks=False))):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        subdirs.append(directory / entry.name)
                    elif entry.is_file(follow_symlinks=False):
                        yield (directory / entry.name).relative_to(project).as_posix()
        except OSError:
            continue
        pending.extend(reversed(subdirs))


def exact_file(project, pattern):
    """Look up only the requested path, with the same spelling and exclusions as a walk."""
    path = project
    parts = pattern.split("/")
    try:
        for i, part in enumerate(parts):
            if part in EXCLUDED or os.path.splitdrive(part)[0]:
                return False
            if sys.platform == "darwin" and part not in os.listdir(path):
                return False
            path /= part
            if not plain_entry(path, directory=i < len(parts) - 1):
                return False
        return os.name != "nt" or path.resolve(strict=True).relative_to(project.resolve()).as_posix() == pattern
    except (OSError, ValueError):
        return False


def check(project, as_of):
    records, issues = load(project)
    successors, graph_issues = topology(records)
    issues.extend(graph_issues)
    issues.extend(catalog_issues(project, records, successors))
    files = None

    @cache
    def matched(item):
        nonlocal files
        pattern = applies(item)
        if "*" not in pattern and not pattern.endswith("/"):
            return exact_file(project, pattern)
        if files is None:
            files = tuple(project_files(project))
        return any(path_matches(pattern, path) for path in files)

    for record in records.values():
        _, issue = read_source(project, record)
        if issue:
            issues.append(issue)
        issues.extend(evidence_issues(project, record))
        if record.id in successors or record.data["status"] != "active":
            continue
        if record.expired(as_of):
            issues.append(record.issue("active_overdue", "active terminal is beyond valid_until", "valid_until"))
            continue
        for item in record.data["applies_to"]:
            if not SYMBOL.fullmatch(item) and not matched(item):
                issues.append(record.issue("applies_to_unmatched", f"no project file matches {item!r}", "applies_to"))
    return sorted(issues)
