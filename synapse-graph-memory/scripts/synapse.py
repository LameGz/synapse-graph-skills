"""Project decisions, change impact and verification evidence."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

# Read commands must also work from a skill directory inside the target project.
sys.dont_write_bytecode = True

from model import SECTIONS, day, section_values, utc_today
from recall import retrieve
from store import check, remember
from impact import impact, explain
from verification import unique_keys


SCALARS = ("id", "title", "rule", "why", "verify", "valid_until", "status", "from_doc")
LISTS = ("applies_to", "supersedes", "evidence", "tags", "verified_by", "symbols")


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
    read.add_argument("--paths", nargs="+", action="extend", default=[])
    read.add_argument("--query", default="")
    read.add_argument("--mode", choices=("mvg", "no-graph"), default="mvg")
    read.add_argument("--limit", type=nonnegative, default=3)
    read.add_argument("--include-verify", action="store_true", help="include verification notes and check IDs")
    read.add_argument("--budget-tokens", "--budget-bytes", type=nonnegative, default=450, metavar="BYTES")
    health = sub.add_parser("check", help="report record and graph problems without writing")
    plan = sub.add_parser("impact", help="trace changes to current decisions, checks and unverified environments")
    change = plan.add_mutually_exclusive_group()
    change.add_argument("--paths", nargs="+", action="extend", default=[], help="project-relative changed files")
    change.add_argument("--base", help="compare the current checkout to this Git revision (default HEAD)")
    plan.add_argument("--symbols", nargs="+", action="extend", default=[], help="scope keys, e.g. module:refundAmount")
    plan.add_argument("--history", type=nonnegative, default=0, metavar="N",
                      help="suggest co-changed tests from up to 500 recent commits")
    plan.add_argument("--results", metavar="JSON", help="check external results against this plan, - for stdin")
    plan.add_argument("--format", choices=("json", "text"), default="json")
    for command in (read, health, plan):
        command.add_argument("--as-of", default=utc_today())
    return cli


def read_object(filename):
    raw = sys.stdin.buffer.read() if filename == "-" else Path(filename).read_bytes()
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def payload(args):
    fields = {key: getattr(args, key) for key in (*SCALARS, *LISTS)
              if getattr(args, key) is not None}
    if args.json is not None:
        if fields:
            raise ValueError("--json and explicit record fields are mutually exclusive")
        fields = read_object(args.json)
        unknown = fields.keys() - {*SCALARS, *LISTS, "source_doc"}
        if unknown:
            raise ValueError(f"unknown JSON fields: {', '.join(sorted(unknown))}")
    if "from_doc" in fields:
        if "source_doc" in fields:
            raise ValueError("from_doc and source_doc are mutually exclusive")
        fields["source_doc"] = fields.pop("from_doc")
    sections = []
    for heading in SECTIONS:
        key = heading.lower()
        if key in fields:
            value = fields.pop(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key} must be a nonempty string")
            value = value.replace("\r\n", "\n").replace("\r", "\n")
            value.encode("utf-8")
            sections.append((heading, value))
    body = "".join(f"\n## {name}\n\n{value}\n" for name, value in sections)
    if section_values(body) != [(name, value.strip("\n")) for name, value in sections]:
        raise ValueError("a heading, fence or comment changed the requested record sections")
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
        elif args.command == "impact":
            if args.history > 500:
                raise ValueError("history limit is 500")
            receipt = read_object(args.results) if args.results is not None else None
            plan = impact(project, args.paths, args.symbols, day(args.as_of), base=args.base,
                          history=args.history, receipt=receipt)
            output = explain(plan) if args.format == "text" else json.dumps(plan, ensure_ascii=False) + "\n"
            sys.stdout.buffer.write(output.encode("utf-8"))
        elif args.command == "recall":
            if not args.paths and not args.query.strip():
                raise ValueError("recall needs --paths or --query")
            graph = args.mode == "mvg"
            sys.stdout.buffer.write(retrieve(project, args.paths, args.query, day(args.as_of),
                                             args.limit, args.budget_tokens, use_applies=graph,
                                             use_supersedes=graph, include_verify=args.include_verify))
        else:
            issues = check(project, day(args.as_of))
            if issues:
                raise ValueError("\n".join(map(str, issues)))
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.stderr.buffer.write((str(error) + "\n").encode("utf-8", errors="backslashreplace"))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
