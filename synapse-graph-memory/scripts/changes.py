"""Read-only change inputs. A weak candidate never satisfies a decision."""

import os
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from model import SYMBOL, local_file, relative
from store import EXCLUDED, exact_file, project_files


def git(project, *args, allow_missing=False):
    process = subprocess.run(["git", "-C", str(project), *args], capture_output=True, timeout=30)
    if allow_missing and process.returncode == 1:
        return ""
    if process.returncode:
        raise ValueError(process.stderr.decode("utf-8", "replace").strip() or "Git operation failed")
    try:
        return process.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Git returned a non-UTF-8 path at byte {exc.start}") from exc


def repo_root(project):
    root = git(project, "rev-parse", "--show-toplevel").rstrip("\r\n")
    if Path(root).resolve() != project.resolve():
        raise ValueError("run impact at the Git root or supply explicit --paths")


def head(project):
    return git(project, "rev-parse", "--quiet", "--verify", "HEAD", allow_missing=True).strip()


def in_worktree(project):
    return bool(shutil.which("git")) and any((p / ".git").exists() for p in (project, *project.parents))


def diff_status(project, revision=None, *, cached=False):
    options = ["--cached"] if cached else []
    revisions = [revision] if revision else []
    data = git(project, "diff", *options, "--no-ext-diff", "--no-textconv", "--name-status",
               "--no-renames", "--ignore-submodules=none", "--relative", "-z", *revisions, "--")
    fields = iter(data.removesuffix("\0").split("\0") if data else ())
    return {path: status for status, path in zip(fields, fields, strict=True)}


def included_git_path(name):
    """Git -z names are already POSIX paths. On POSIX a backslash is a filename byte."""
    parts = name.removesuffix("/").split("/")
    if (any(p in ("", ".", "..") for p in parts)
            or (os.name == "nt" and ("\\" in name or ":" in name))):
        raise ValueError(f"invalid Git path: {name!r}")
    return not EXCLUDED.intersection(parts)


def git_entries(project, *args):
    """Read index or tree modes and object IDs without splitting whitespace in paths."""
    for entry in git(project, *args).split("\0"):
        if entry:
            header, path = entry.split("\t", 1)
            yield path, header.split()


def index_entries(project, names):
    return {path: fields for path, fields in git_entries(project, "ls-files", "--stage", "-z") if path in names}


def staged_gaps(project, paths, staged, index=None):
    """Bind staged edits that aren't represented by the selected worktree bytes."""
    selected = staged.keys() & set(paths)
    if not selected:
        return []
    dirty = diff_status(project)
    if index is None:
        index = index_entries(project, selected)
    gaps = []
    for path in sorted(selected):
        # A staged deletion can be recreated as an untracked or ignored file.
        if path in dirty or (staged[path] == "D" and exact_file(project, path)):
            blob = index[path][1] if path in index else None
            gaps.append(dict(code="staged_worktree_diff", path=path, blob=blob))
    return gaps


def changed_paths(project, base):
    repo_root(project)
    tip = head(project)
    revision = tip
    if base is not None:
        revision = git(project, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip()
    tracked = diff_status(project, revision) if revision else {}
    # With no HEAD, --cached compares the index to the empty tree.
    staged = diff_status(project, "HEAD" if tip else None, cached=True)
    others = set(git(project, "ls-files", "--others", "--exclude-standard", "-z").split("\0")) - {""}
    names = tracked.keys() | others
    if base is None:
        names.update(staged)
    names = {name for name in names if included_git_path(name)}
    gaps = [dict(code="nested_repo", path=name) for name in sorted(names) if name.endswith("/")]
    paths = sorted(name for name in names if not name.endswith("/"))
    if not paths:
        return paths, gaps

    index = index_entries(project, names)
    links = {name for name, fields in index.items() if fields[0] == "160000"}
    if revision and any(tracked.get(p) in ("D", "T") for p in paths):
        links.update(name for name, fields in git_entries(project, "ls-tree", "-rz", revision)
                     if fields[0] == "160000" and name in names)
    gaps.extend(staged_gaps(project, paths, staged, index))
    for path in paths:
        file = local_file(project, path)
        if path in links:
            commit = head(file) if file.is_dir() and (file / ".git").exists() else None
            gaps.append(dict(code="submodule_changed", path=path, commit=commit))
        elif tracked.get(path) == "D" or not file.is_file():
            gaps.append(dict(code="source_deleted", path=path))
    return paths, gaps


def normalize(project, paths, symbols, base):
    if base is not None and paths:
        raise ValueError("--base and --paths are mutually exclusive")
    for symbol in symbols:
        if not SYMBOL.fullmatch(symbol):
            raise ValueError(f"invalid scope symbol: {symbol!r}")
    if base is not None or not (paths or symbols):
        paths, gaps = changed_paths(project, base)
    else:
        paths = sorted(set(map(relative, paths)))
        gaps = []
        for path in paths:
            if path.endswith("/") or local_file(project, path).is_dir():
                raise ValueError(f"expected a changed file: {path!r}")
            if not exact_file(project, path):
                gaps.append(dict(code="source_missing", path=path))
        if paths and in_worktree(project):
            gaps.extend(staged_gaps(project, paths, diff_status(project, cached=True)))
    return paths, sorted(set(symbols)), gaps


def test_stem(path):
    file = PurePosixPath(path)
    if (file.name.lower() in ("conftest.py", "__init__.py") or file.name.lower().startswith("readme")
            or file.suffix.lower() in (".md", ".json", ".txt", ".yml", ".yaml")):
        return None
    stem = file.stem.lower()
    if stem.startswith("test_"):
        return stem[5:]
    match = re.fullmatch(r"(.+?)(?:[._-]?(?:test|spec)s?)", stem)
    if match and (file.stem.endswith(("Test", "Tests", "Spec", "Specs"))
                  or re.search(r"[._-](test|spec)s?$", stem)):
        return match[1]
    if any(part.lower() in ("tests", "__tests__", "test", "spec") for part in file.parts[:-1]):
        return stem
    return None


def cochanges(project, paths, history):
    """Bounded first-parent history. Ignore mass edits and renames as causal evidence."""
    repo_root(project)
    if not head(project):
        return Counter()
    log = git(project, "log", "--first-parent", "--no-merges", f"-{history}", "-z",
              "--format=format:%x00%H%x00", "--name-only", "--no-renames", "--")
    counts = Counter()
    for chunk in re.split(r"\x00[0-9a-f]{40,64}\x00\n?", log):
        files = {name for name in chunk.split("\0") if name}
        if not files or len(files) > 50:
            continue
        for source in files.intersection(paths):
            for target in files.difference(paths):
                if test_stem(target):
                    counts[source, target] += 1
    return counts


def visible_files(project):
    if not in_worktree(project):
        yield from project_files(project)
        return
    listing = git(project, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    for name in listing.split("\0"):
        if name and included_git_path(name) and not name.endswith("/"):
            yield name


def candidates(project, paths, history):
    if not paths:
        return []
    sources = defaultdict(list)
    hints = []
    tests = {name: stem for name in visible_files(project) if (stem := test_stem(name))}
    for path in paths:
        if test_stem(path):
            if path in tests and exact_file(project, path):
                hints.append(dict(test=path, source=path, basis="changed_test"))
        else:
            sources[PurePosixPath(path).stem.lower()].append(path)
    for file, stem in tests.items():
        if stem in sources and exact_file(project, file):
            for source in sources[stem]:
                hints.append(dict(test=file, source=source, basis="name"))
    if history:
        for (source, target), count in cochanges(project, paths, history).items():
            if target in tests and exact_file(project, target):
                hints.append(dict(test=target, source=source, basis="cochange", count=count))
    return sorted(hints, key=lambda h: (-h.get("count", 0), h["test"], h["source"], h["basis"]))
