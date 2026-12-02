"""Synapse's three explicit project commands."""

import argparse
import json
import sys
from pathlib import Path

# Read commands must also work from a skill directory inside the target project.
sys.dont_write_bytecode = True

from model import SECTIONS, day, utc_today
from recall import retrieve
from store import check, remember


SCALARS = ("id", "title", "rule", "why", "verify", "valid_until", "status", "from_doc")
LISTS = ("applies_to", "supersedes", "evidence", "tags")


def nonnegative(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected a nonnegative integer") from error
    if number < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative integer")
    return number


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", default=".", type=Path)
    sub = cli.add_subparsers(dest="command", required=True)
    write = sub.add_parser("remember", help="explicitly publish or replace a record")
    write.add_argument("--json", help="read a JSON object from a file, or - for stdin")
    write.add_argument("--replace", action="store_true")
    for key in SCALARS:
        write.add_argument("--" + key.replace("_", "-"))
    for key in LISTS:
        write.add_argument("--" + key.replace("_", "-"), action="append")
    read = sub.add_parser("recall", help="retrieve relevant decisions as UTF-8 JSON Lines")
    read.add_argument("--paths", nargs="+", default=[])
    read.add_argument("--query", default="")
    read.add_argument("--mode", choices=("mvg", "no-graph"), default="mvg")
    read.add_argument("--limit", type=nonnegative, default=3)
    read.add_argument("--budget-tokens", type=nonnegative, default=450, metavar="BYTES")
    health = sub.add_parser("check", help="report record and graph problems without writing")
    for command in (read, health):
        command.add_argument("--as-of", default=utc_today())
    return cli


def unique_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON field {key!r}")
        data[key] = value
    return data


def payload(args):
    fields = {key: getattr(args, key) for key in (*SCALARS, *LISTS)
              if getattr(args, key) is not None}
    if args.json is not None:
        if fields:
            raise ValueError("--json and explicit record fields are mutually exclusive")
        raw = sys.stdin.buffer.read() if args.json == "-" else Path(args.json).read_bytes()
        fields = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
        if not isinstance(fields, dict):
            raise ValueError("--json requires a JSON object")
        unknown = fields.keys() - {*SCALARS, *LISTS, "source_doc"}
        if unknown:
            raise ValueError(f"unknown JSON fields: {', '.join(sorted(unknown))}")
    fields.setdefault("status", "active")
    fields.setdefault("evidence", [])
    if "from_doc" in fields:
        if "source_doc" in fields:
            raise ValueError("from_doc and source_doc are mutually exclusive")
        fields["source_doc"] = fields.pop("from_doc")
    if "source_doc" in fields and isinstance(fields["evidence"], list):
        pointer = fields["source_doc"]
        if pointer not in fields["evidence"]:
            fields["evidence"].append(pointer)
    sections = []
    for heading in SECTIONS:
        key = heading.lower()
        if key in fields:
            value = fields.pop(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key} must be a nonempty string")
            value = value.replace("\r\n", "\n").replace("\r", "\n")
            value.encode("utf-8")
            sections.append(f"## {heading}\n\n{value}")
    body = "\n" + "\n\n".join(sections) + "\n" if sections else ""
    return fields, body


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        project = args.project.resolve()
        if not project.is_dir():
            raise ValueError(f"project directory does not exist: {project}")
        if args.command == "remember":
            fields, body = payload(args)
            remember(project, fields, body, args.replace)
        elif args.command == "recall":
            if not args.paths and not args.query.strip():
                raise ValueError("recall needs --paths or --query")
            graph = args.mode == "mvg"
            sys.stdout.buffer.write(retrieve(project, args.paths, args.query, day(args.as_of),
                                             args.limit, args.budget_tokens, use_applies=graph,
                                             use_supersedes=graph))
        else:
            issues = check(project, day(args.as_of))
            if issues:
                raise ValueError("\n".join(map(str, issues)))
    except (OSError, ValueError) as error:
        sys.stderr.buffer.write((str(error) + "\n").encode("utf-8", errors="backslashreplace"))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
