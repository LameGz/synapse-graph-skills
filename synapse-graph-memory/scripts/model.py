"""The record format and repository-local references."""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import PurePosixPath


ID = re.compile(r"rec_[a-z0-9][a-z0-9_-]*")
SYMBOL = re.compile(r"(?:config|contract|module):[A-Za-z0-9_]+(?:[.-][A-Za-z0-9_]+)*")
URL = re.compile(r"https?://[^/\s][^\s]*")
KEY = re.compile(r"([a-z_]+):(?: (.*))?")
REQUIRED = ("id", "title", "status", "created", "updated", "evidence")
LISTS = ("evidence", "applies_to", "supersedes", "tags")
FIELDS = (*REQUIRED, "valid_until", *LISTS[1:], "source_doc")
SECTIONS = ("Rule", "Why", "Verify")
ATX = re.compile(r" {0,3}(#{1,6})[ \t]+(.+?)\s*")
SETEXT = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
FENCE = re.compile(r" {0,3}(~{3,}|\x60{3,})(.*)")


@dataclass(order=True)
class Issue:
    path: str
    line: int
    code: str
    reason: str

    def __str__(self):
        return f"{self.path}:{self.line}: {self.code}: {self.reason}"


class Invalid(ValueError):
    def __init__(self, issue):
        self.issue = issue
        super().__init__(str(issue))


@dataclass
class Record:
    data: dict
    body: str
    path: str
    lines: dict

    @property
    def id(self):
        return self.data["id"]

    @property
    def published(self):
        return self.data["status"] != "draft"

    def issue(self, code, reason, field="id"):
        return Issue(self.path, self.lines.get(field, 1), code, reason)

    def expired(self, as_of):
        until = self.data.get("valid_until")
        return self.data["status"] == "expired" or (until is not None and until < as_of)


def utc_today():
    return datetime.now(timezone.utc).date().isoformat()


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("expected YYYY-MM-DD")
    date.fromisoformat(value)
    return value


def relative(value):
    value = value.replace("\\", "/")
    if value.startswith("/") or re.match(r"[A-Za-z]:", value) or ".." in value.split("/"):
        raise ValueError(f"expected a repository-relative path, got {value!r}")
    normalized = PurePosixPath(value).as_posix()
    if normalized == ".":
        raise ValueError(f"expected a file or directory path, got {value!r}")
    return normalized + ("/" if value.endswith("/") else "")


def applies(value):
    if SYMBOL.fullmatch(value):
        return value
    path = relative(value)
    if any("**" in part and part != "**" for part in path.split("/")):
        raise ValueError(f"** must occupy a whole path segment in {value!r}")
    return path


def doc_pointer(value):
    path, marker, heading = value.partition("#")
    if not marker or not path or not heading.strip() or URL.fullmatch(value):
        raise ValueError("expected a local Markdown path followed by # and a heading")
    path = relative(path)
    if not path.lower().endswith((".md", ".markdown")):
        raise ValueError("source_doc must point to a Markdown file")
    return path, heading


def evidence_path(value):
    if URL.fullmatch(value):
        return None
    path, _, _ = value.partition("#")
    return relative(path)


def local_file(project, path):
    candidate = project / path
    if not candidate.resolve().is_relative_to(project.resolve()):
        raise ValueError(f"path leaves the project: {path!r}")
    return candidate


def scalar(value):
    if value.startswith('"'):
        result = json.loads(value)
        if isinstance(result, str):
            return result
    elif value and value == value.strip() and not re.match(r"[\[\]{|>'!&]|\*(?:\w|$)|-(?: |$)", value):
        if not re.search(r":\s", value):
            return value
    raise ValueError("expected a plain or JSON double-quoted string")


def format_scalar(value):
    if value != value.strip() or re.search(r"""[:'"\\#\[\]{}\x60]""", value):
        return json.dumps(value, ensure_ascii=False)
    try:
        scalar(value)
    except ValueError:
        return json.dumps(value, ensure_ascii=False)
    return value


def headings(lines):
    """Yield heading position, content start, level and title outside fences."""
    fence = ""
    previous = ""
    for index, line in enumerate(lines):
        opening = FENCE.fullmatch(line)
        if opening:
            mark, rest = opening.groups()
            if not fence:
                fence = mark
            elif mark.startswith(fence) and not rest.strip():
                fence = ""
            previous = ""
            continue
        if fence:
            continue
        atx = ATX.fullmatch(line)
        if atx:
            yield index, index + 1, len(atx[1]), re.sub(r"[ \t]+#+$", "", atx[2]).strip()
            previous = ""
        elif previous and SETEXT.fullmatch(line):
            yield index - 1, index + 1, 1 if line.lstrip().startswith("=") else 2, previous
            previous = ""
        else:
            previous = line.strip() if len(line) - len(line.lstrip()) < 4 else ""


def section_values(body):
    lines = body.split("\n")
    matches = list(headings(lines))
    sections = []
    for index, (start, end, level, name) in enumerate(matches):
        if level == 2 and name in SECTIONS and ATX.fullmatch(lines[start]):
            stop = next((line for line, _, depth, _ in matches[index + 1:] if depth <= level), len(lines))
            sections.append((name, "\n".join(lines[end:stop]).strip("\n")))
    return sections


def validate(record):
    data = record.data
    for field in REQUIRED:
        if field not in data:
            raise Invalid(record.issue("format", f"missing field {field}", field))
    for field in data:
        value = data[field]
        try:
            if field in LISTS:
                if not isinstance(value, list):
                    raise ValueError("expected a list")
                items = value
            else:
                items = [value]
            for item in items:
                if not isinstance(item, str) or not item.strip() or any(c in item for c in "\n\r\0"):
                    raise ValueError("expected a nonempty single-line string")
                item.encode("utf-8")
                if field in ("id", "supersedes") and not ID.fullmatch(item):
                    raise ValueError(f"invalid record ID {item!r}")
                if field == "status" and item not in ("draft", "active", "expired"):
                    raise ValueError("expected draft, active or expired")
                if field in ("created", "updated", "valid_until"):
                    day(item)
                if field == "applies_to":
                    applies(item)
                if field == "source_doc":
                    doc_pointer(item)
                if field == "evidence":
                    evidence_path(item)
        except ValueError as error:
            raise Invalid(record.issue("format", f"{field}: {error}", field)) from error
    if record.published and not data["evidence"]:
        raise Invalid(record.issue("format", "published records require evidence", "evidence"))
    if len(record.body.removesuffix("\n").split("\n")) > 30:
        raise Invalid(record.issue("format", "body exceeds 30 lines", "_body"))
    sections = section_values(record.body)
    names = [name for name, _ in sections]
    expected = [name for name in SECTIONS if "source_doc" not in data or name in names]
    if names != expected or any(not content.strip() for _, content in sections):
        raise Invalid(record.issue("format", "expected nonempty ## Rule, ## Why, ## Verify in order",
                                   "_body"))
    for field in LISTS:
        data.setdefault(field, [])
    return record


def parse(text, path):
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    lines = text.split("\n")
    if "\r" in text:
        line = text[:text.index("\r")].count("\n") + 1
        raise Invalid(Issue(path, line, "format", "expected LF or CRLF line endings"))
    data, locations = {}, {}
    current = None
    if lines[0] != "---":
        raise Invalid(Issue(path, 1, "format", "expected opening ---"))
    for index, line in enumerate(lines[1:], 2):
        try:
            if line.startswith("  - ") and current is not None:
                data[current].append(scalar(line[4:]))
                continue
            match = KEY.fullmatch(line)
            if not match and line != "---":
                raise ValueError("expected a field, list item or closing ---")
            if current is not None and not data[current]:
                raise ValueError(f"empty {current} must be written as []")
            if line == "---":
                locations["_body"] = index + 1
                break
            key, value = match.groups()
            if key not in FIELDS or key in data:
                raise ValueError(f"unknown or duplicate field {key!r}")
            locations[key] = index
            current = None
            if key in LISTS:
                if value is None:
                    current = key
                elif value != "[]":
                    raise ValueError("expected an indented list or []")
                data[key] = []
            else:
                data[key] = scalar(value or "")
        except ValueError as error:
            raise Invalid(Issue(path, index, "format", str(error))) from error
    else:
        raise Invalid(Issue(path, len(lines), "format", "missing closing ---"))
    return validate(Record(data, "\n".join(lines[index:]), path, locations))


def serialize(record):
    lines = ["---"]
    for key in FIELDS:
        if key not in record.data:
            continue
        value = record.data[key]
        if isinstance(value, list):
            lines.append(f"{key}:" if value else f"{key}: []")
            lines.extend(f"  - {format_scalar(item)}" for item in value)
        else:
            lines.append(f"{key}: {format_scalar(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n" + record.body


def source_rule(project, source):
    path, name = doc_pointer(source)
    text = local_file(project, path).read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    titles = list(headings(lines))
    matches = [index for index, (_, _, _, title) in enumerate(titles) if title == name]
    if len(matches) != 1:
        raise ValueError(f"{source!r}: expected one matching heading, found {len(matches)}")
    index = matches[0]
    start = titles[index][1]
    stop = titles[index + 1][0] if index + 1 < len(titles) else len(lines)
    paragraph = []
    fence = ""
    for line in lines[start:stop]:
        opening = FENCE.fullmatch(line)
        block = re.match(r" {0,3}(?:[-*+] |>|[0-9]+[.)] )| {4}|\t", line)
        divider = re.fullmatch(r" {0,3}(?:(?:- *){3,}|(?:\* *){3,}|(?:_ *){3,})", line)
        if not line.strip() or opening or fence or block or divider:
            if paragraph:
                break
            if opening:
                mark, rest = opening.groups()
                if not fence:
                    fence = mark
                elif mark.startswith(fence) and not rest.strip():
                    fence = ""
        else:
            paragraph.append(line)
    if not paragraph:
        raise ValueError(f"{source!r}: heading has no paragraph")
    return "\n".join(paragraph).strip()
