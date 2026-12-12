"""Read-only change inputs. A weak candidate never satisfies a decision."""

import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from model import SYMBOL, local_file, relative
from store import project_files


def git(project, *args, allow_missing=False):
    process = subprocess.run(["git", "-C", str(project), *args], capture_output=True, timeout=30)
    if allow_missing and process.returncode == 1:
        return ""
    if process.returncode:
        raise ValueError(process.stderr.decode("utf-8", "replace").strip() or "Git operation failed")
    return process.stdout.decode("utf-8")


def repo_root(project):
    root = git(project, "rev-parse", "--show-toplevel").rstrip("\r\n")
    if Path(root).resolve() != project.resolve():
        raise ValueError("run impact at the Git root or supply explicit --paths")


def head(project):
    return git(project, "rev-parse", "--quiet", "--verify", "HEAD", allow_missing=True).strip()


def changed_paths(project, base):
    repo_root(project)
    if base is not None:
        revision = git(project, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip()
    else:
        # In a repository without a first commit, every staged file is new.
        revision = head(project)
    if revision:
        tracked = git(project, "diff", "--no-ext-diff", "--no-textconv", "--name-only",
                      "--no-renames", "-z", revision, "--")
    else:
        tracked = git(project, "ls-files", "--cached", "-z")
    others = git(project, "ls-files", "--others", "--exclude-standard", "-z")
    return [x for x in (tracked + others).split("\0") if x and x != ".synapse/.lock"]


def normalize(project, paths, symbols, base):
    if base is not None and paths:
        raise ValueError("--base and --paths are mutually exclusive")
    from_git = base is not None or not (paths or symbols)
    if from_git:
        paths = changed_paths(project, base)
    normalized = set()
    for path in paths:
        value = relative(path)
        file = local_file(project, value)
        if value.endswith("/") or (not from_git and file.is_dir()):
            raise ValueError(f"expected a changed file: {path!r}")
        normalized.add(value)
    for symbol in symbols:
        if not SYMBOL.fullmatch(symbol):
            raise ValueError(f"invalid scope symbol: {symbol!r}")
    return sorted(normalized), sorted(set(symbols))


def test_stem(path):
    file = PurePosixPath(path)
    stem = file.stem.lower()
    if stem.startswith("test_"):
        return stem[5:]
    match = re.fullmatch(r"(.+?)(?:[._-]?(?:test|spec)s?)", stem)
    if match and (file.stem.endswith(("Test", "Tests", "Spec"))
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


def candidates(project, paths, history):
    if not paths:
        return []
    sources = defaultdict(list)
    hints = []
    for path in paths:
        if test_stem(path):
            if local_file(project, path).is_file():
                hints.append(dict(test=path, source=path, basis="changed_test"))
        else:
            sources[PurePosixPath(path).stem.lower()].append(path)
    for file in project_files(project):
        stem = test_stem(file)
        if stem and stem in sources and local_file(project, file).is_file():
            for source in sources[stem]:
                hints.append(dict(test=file, source=source, basis="name"))
    if history:
        for (source, target), count in cochanges(project, paths, history).items():
            if local_file(project, relative(target)).is_file():
                hints.append(dict(test=target, source=source, basis="cochange", count=count))
    return sorted(hints, key=lambda h: (-h.get("count", 0), h["test"], h["source"], h["basis"]))
