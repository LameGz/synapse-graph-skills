"""The record format and repository-local references."""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import urlsplit


ID = re.compile(r"rec_[a-z0-9][a-z0-9_-]*")
CHECK_ID = re.compile(r"[a-z][a-z0-9_-]*")
SYMBOL = re.compile(r"(?:config|contract|module):[A-Za-z0-9_]+(?:[.-][A-Za-z0-9_]+)*")
URL = re.compile(r"https?://[^/\s][^\s]*")
KEY = re.compile(r"([a-z_]+):(?: (.*))?")
REQUIRED = ("id", "title", "status", "created", "updated", "evidence")
DEFAULT_LISTS = ("applies_to", "supersedes", "tags")
LISTS = ("evidence", *DEFAULT_LISTS, "verified_by", "symbols")
FIELDS = (*REQUIRED, "valid_until", *LISTS[1:], "source_doc")
SECTIONS = ("Rule", "Why", "Verify")
ATX = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*")
SETEXT = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
FENCE = re.compile(r" {0,3}(~{3,}|\x60{3,})(.*)")
LIST_ITEM = re.compile(r" {0,3}(?:[-*+] |[0-9]+[.)] )")
BLOCK_START = re.compile(r" {0,3}(?:[-*+] |>|[0-9]+[.)] )| {4}|\t")
DIVIDER = re.compile(r" {0,3}(?:(?:- *){3,}|(?:\* *){3,}|(?:_ *){3,})")
HTTP_PREFIX = re.compile(r"https?://", re.IGNORECASE)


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
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid calendar date: {value}") from exc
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


def valid_url(value):
    if not URL.fullmatch(value):
        return False
    parts = urlsplit(value)
    try:
        parts.port
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def doc_pointer(value):
    path, marker, heading = value.partition("#")
    if not marker or not path or not heading.strip() or HTTP_PREFIX.match(value):
        raise ValueError("expected a local Markdown path followed by # and a heading")
    path = relative(path)
    if not path.lower().endswith((".md", ".markdown")):
        raise ValueError("source_doc must point to a Markdown file")
    return path, heading


def evidence_path(value):
    if HTTP_PREFIX.match(value):
        if not valid_url(value):
            raise ValueError(f"invalid HTTP(S) URL: {value!r}")
        return None
    path, _, _ = value.partition("#")
    return relative(path)


def local_file(project, path):
    candidate = project / path
    try:
        resolved = candidate.resolve()
    except RuntimeError as error:  # Symlink loops on Python 3.10–3.12
        raise ValueError(f"cannot resolve project path: {path!r}") from error
    if not resolved.is_relative_to(project.resolve()):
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


def prose_lines(lines, *, state=None):
    """Mask fenced code and HTML comment blocks without moving line numbers."""
    fence = ""
    commented = False
    for line in lines:
        if not fence:
            block_comment = not commented and line.lstrip().startswith("<!--")
            out, rest = [], line
            while rest:
                if commented:
                    _, end, rest = rest.partition("-->")
                    commented = not end
                else:
                    before, start, after = rest.partition("<!--")
                    out.append(before)
                    if not start:
                        break
                    _, end, rest = after.partition("-->")
                    commented = not end
            line = "" if block_comment else "".join(out)
        opening = FENCE.fullmatch(line)
        if opening:
            mark, rest = opening.groups()
            if not fence:
                if mark[0] == "`" and "`" in rest:
                    opening = None
                else:
                    fence = mark
            elif mark.startswith(fence) and not rest.strip():
                fence = ""
            else:
                opening = None
        yield "" if opening or fence else line
    if state is not None:
        state["unclosed"] = bool(fence or commented)


def headings(lines, masked=None):
    """Yield heading position, content start, level and title outside fences."""
    previous = ""
    source = masked if masked is not None else prose_lines(lines)
    for index, line in enumerate(source):
        atx = ATX.fullmatch(line)
        if atx and ATX.fullmatch(lines[index]):
            yield index, index + 1, len(atx[1]), re.sub(r"[ \t]+#+$", "", atx[2] or "").strip()
            previous = ""
        elif previous and SETEXT.fullmatch(line):
            yield index - 1, index + 1, 1 if line.lstrip().startswith("=") else 2, previous
            previous = ""
        else:
            previous = "" if (BLOCK_START.match(line) or DIVIDER.fullmatch(line)) else line.strip()


def section_values(body):
    lines = body.split("\n")
    state = {}
    masked = list(prose_lines(lines, state=state))
    if state["unclosed"]:
        raise ValueError("unclosed fenced code block or HTML comment")
    matches = [heading for heading in headings(lines, masked) if heading[2] <= 2]
    prefix_end = matches[0][0] if matches else len(lines)
    if any(line.strip() for line in lines[:prefix_end]):
        raise ValueError("unexpected text before section heading")
    sections = []
    for index, (start, end, level, name) in enumerate(matches):
        if level != 2 or name not in SECTIONS or not ATX.fullmatch(lines[start]):
            raise ValueError(f"unexpected heading {lines[start]!r}, use ### for subsections")
        stop = matches[index + 1][0] if index + 1 < len(matches) else len(lines)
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
                if field == "verified_by" and not CHECK_ID.fullmatch(item):
                    raise ValueError(f"invalid check ID {item!r}")
                if field == "symbols" and not SYMBOL.fullmatch(item):
                    raise ValueError(f"expected an exact symbol, got {item!r}")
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
            if field == "verified_by" and len(set(items)) != len(items):
                raise ValueError("duplicate check ID")
        except ValueError as error:
            raise Invalid(record.issue("format", f"{field}: {error}", field)) from error
    if data["updated"] < data["created"]:
        raise Invalid(record.issue("format", "updated cannot precede created", "updated"))
    if data.get("symbols"):
        scopes = data.get("applies_to", [])
        if len(scopes) != 1 or SYMBOL.fullmatch(scopes[0]):
            raise Invalid(record.issue("format", "symbols must narrow exactly one path pattern", "symbols"))
    if record.published and not data["evidence"]:
        raise Invalid(record.issue("format", "published records require evidence", "evidence"))
    if len(record.body.removesuffix("\n").split("\n")) > 30:
        raise Invalid(record.issue("format", "body exceeds 30 lines", "_body"))
    try:
        sections = section_values(record.body)
    except ValueError as error:
        raise Invalid(record.issue("format", str(error), "_body")) from error
    names = [name for name, _ in sections]
    if "source_doc" in data and "Rule" in names:
        raise Invalid(record.issue("format", "source_doc and ## Rule are mutually exclusive", "source_doc"))
    expected = [name for name in SECTIONS if "source_doc" not in data or name in names]
    if names != expected or any(not content.strip() for _, content in sections):
        raise Invalid(record.issue("format", "expected nonempty ## Rule, ## Why, ## Verify in order",
                                   "_body"))
    for field in DEFAULT_LISTS:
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


def source_rule(project, source, *, record_path=None):
    path, name = doc_pointer(source)
    document = local_file(project, path)
    if record_path is not None and record_path.exists() and document.samefile(record_path):
        raise ValueError("a record cannot use itself as its source document")
    text = document.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    titles = list(headings(lines))
    matches = [index for index, (_, _, _, title) in enumerate(titles) if title == name]
    if len(matches) != 1:
        raise ValueError(f"{source!r}: expected one matching heading, found {len(matches)}")
    index = matches[0]
    start = titles[index][1]
    stop = titles[index + 1][0] if index + 1 < len(titles) else len(lines)
    paragraph = []
    in_list = False
    for line in prose_lines(lines[start:stop]):
        if not line.strip():
            if paragraph:
                break
            in_list = False
            continue
        is_list = bool(LIST_ITEM.match(line))
        if is_list or BLOCK_START.match(line) or DIVIDER.fullmatch(line) or in_list:
            if paragraph:
                break
            if is_list:
                in_list = True
        else:
            paragraph.append(line)
    if not paragraph:
        raise ValueError(f"{source!r}: heading has no paragraph")
    return "\n".join(paragraph).strip()
