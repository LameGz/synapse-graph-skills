"""Build or verify the single Synapse skill package."""

import argparse
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
SKILL = "synapse-graph-memory"
PACKAGE = ROOT / f"{SKILL}.skill"
EXAMPLE = "examples/ledger"
MEMBERS = (
    "LICENSE",
    "NOTICE",
    "SKILL.md",
    *(f"scripts/{name}.py" for name in (
        "model", "recall", "store", "synapse", "changes", "impact", "verification")),
    "adapters/install_adapter.py", "adapters/hosts/instructions.md", "adapters/hosts/cursor.mdc",
    f"{EXAMPLE}/.synapse/checks.json",
    *(f"{EXAMPLE}/src/{name}.ts" for name in ("ledger/close", "payment/refund")),
    *(f"{EXAMPLE}/docs/{name}.md" for name in ("day-cut", "retry-v1", "retry-v2")),
    *(f"{EXAMPLE}/.synapse/records/{name}.md" for name in (
        "rec_rounding", "rec_close", "rec_cutoff", "rec_retry_v1", "rec_retry_v2", "rec_retry_v3", "rec_promo")),
)


def sources():
    files = {}
    for member in sorted(MEMBERS):
        name = f"{SKILL}/{member}"
        source = ROOT / (member if member.startswith("adapters/") or member in ("LICENSE", "NOTICE") else name)
        content = source.read_bytes()
        content.decode("utf-8")
        if b"\r" in content:
            raise ValueError(f"expected LF text: {name}")
        files[name] = content
    return files


def package(files):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=ROOT, suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
        with ZipFile(temp, "w") as archive:
            for name, content in files.items():
                archive.writestr(ZipInfo(name), content, compress_type=ZIP_DEFLATED)
        if os.name != "nt":
            mask = os.umask(0o022)
            os.umask(mask)
            temp.chmod(0o666 & ~mask)
        os.replace(temp, PACKAGE)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def check(files):
    with ZipFile(PACKAGE) as archive:
        counts = Counter(archive.namelist())
        missing = sorted(files.keys() - counts.keys())
        unexpected = sorted(counts.keys() - files.keys())
        duplicates = sorted(name for name, count in counts.items() if count > 1)
        drift = [name for name, content in files.items()
                 if counts[name] == 1 and archive.read(name) != content]
    for label, members in (("missing", missing), ("unexpected", unexpected),
                           ("duplicate", duplicates), ("byte drift", drift)):
        for name in members:
            print(f"{label}: {name}", file=sys.stderr)
    return not (missing or unexpected or duplicates or drift)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--package", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        files = sources()
        if args.package:
            package(files)
        elif not check(files):
            return 1
    except (OSError, ValueError, BadZipFile, RuntimeError, NotImplementedError) as error:
        print(f"{PACKAGE.name}: {error}", file=sys.stderr)
        return 1
    print(f"{PACKAGE.name}: {len(files)} members {'packaged' if args.package else 'verified'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
