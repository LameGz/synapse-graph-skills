"""Install Synapse's declarative rules into an existing project."""

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path


ADAPTERS = Path(__file__).resolve().parent
HOSTS = {
    "codex": "AGENTS.md",
    "claude-code": "CLAUDE.md",
    "gemini-cli": "GEMINI.md",
    "cursor": ".cursor/rules/synapse.mdc",
}
MARKERS = ("<!-- synapse:begin -->", "<!-- synapse:end -->")
BOM = b"\xef\xbb\xbf"


def resolve_shell(host, shell="auto"):
    if shell != "auto":
        return shell
    return "pwsh" if os.name == "nt" and host != "claude-code" else "sh"


def quote(path, shell):
    value = path.as_posix()
    if shell == "pwsh":
        value = re.sub(r'["$\x60]', lambda match: chr(96) + match[0], value)
    else:
        value = re.sub(r'["$\\\x60]', lambda match: "\\" + match[0], value)
    return f'"{value}"'


def template(host, script, shell="auto"):
    mode = resolve_shell(host, shell)
    interpreter = quote(Path(sys.executable).absolute(), mode)
    prefix = "& " if mode == "pwsh" else ""
    command = f'{prefix}{interpreter} {quote(script, mode)} --project "."'
    instructions = (ADAPTERS / "hosts/instructions.md").read_text(encoding="utf-8").rstrip("\n")
    block = "\n".join([MARKERS[0], instructions.replace("@COMMAND@", command), MARKERS[1]])
    if host == "cursor":
        cursor = (ADAPTERS / "hosts/cursor.mdc").read_text(encoding="utf-8")
        return cursor.replace("@INSTRUCTIONS@", block)
    return block + "\n"


def marker_spans(text):
    matches = []
    for marker in MARKERS:
        hits = list(re.finditer(rf"(?m)^{re.escape(marker)}(?=\r?$)", text))
        if text.count(marker.removesuffix(" -->")) != len(hits) or len(hits) > 1:
            raise ValueError("invalid or duplicate Synapse markers")
        matches.extend(hits)
    if matches and (len(matches) != 2 or matches[0].start() >= matches[1].start()):
        raise ValueError("missing or reversed Synapse markers")
    return matches


def integrate(old, rendered, host):
    bom = BOM if old.startswith(BOM) else b""
    text = old[len(bom):].decode("utf-8")
    spans = marker_spans(text)
    newline_match = re.search(r"\r\n|\n", text)
    newline = newline_match[0] if newline_match else "\n"
    if spans:
        start, end = spans[0].start(), spans[1].end()
        start_block = rendered.index(MARKERS[0])
        end_block = rendered.index(MARKERS[1]) + len(MARKERS[1])
        block = rendered[start_block:end_block]
        previous = text[start:end]
        if previous.replace("\r\n", "\n") == block:
            return old
        line_ending = re.search(r"\r\n|\n", previous)
        block = block.replace("\n", line_ending[0] if line_ending else newline)
        merged = text[:start] + block + text[end:]
    elif host == "cursor":
        if text.strip():
            raise ValueError("Cursor rules already exist without Synapse markers")
        merged = rendered.replace("\n", newline)
    else:
        separator = ("" if text.endswith("\n") else newline) + newline if text else ""
        merged = text + separator + rendered.replace("\n", newline)
    return bom + merged.encode("utf-8")


def install(host, project, root, *, shell="auto"):
    if not project.is_dir():
        raise ValueError(f"project directory does not exist: {project}")
    script = root / "scripts/synapse.py"
    if not script.is_file():
        raise ValueError(f"Synapse script does not exist: {script}")
    target = project / HOSTS[host]
    ensure_target(project, target)
    existed = target.exists()
    old = target.read_bytes() if existed else b""
    content = integrate(old, template(host, script, shell), host)
    if existed and content == old:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    ensure_target(project, target)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(content)
        ensure_target(project, target)
        if existed:
            if not target.exists() or target.read_bytes() != old:
                raise ValueError("host rules changed or removed during install")
            temp.chmod(target.stat().st_mode)
            os.replace(temp, target)
        else:
            if target.exists():
                raise ValueError("host rules appeared during install")
            if os.name != "nt":
                mask = os.umask(0o022)
                os.umask(mask)
                temp.chmod(0o666 & ~mask)
            if os.name == "nt":
                os.rename(temp, target)
            else:
                os.link(temp, target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def ensure_target(project, target):
    if (target.is_symlink() or target.is_dir()
            or not target.resolve().is_relative_to(project.resolve())):
        raise ValueError("host rules must be regular files inside the project")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=("list", *HOSTS))
    parser.add_argument("--project", type=Path, default=Path("."))
    root = ADAPTERS.parent
    if not (root / "scripts/synapse.py").is_file():
        root = root / "synapse-graph-memory"
    parser.add_argument("--synapse-root", type=Path, default=root)
    parser.add_argument("--shell", choices=("auto", "pwsh", "sh"), default="auto")
    args = parser.parse_args()
    if args.host == "list":
        for host, file in HOSTS.items():
            print(f"{host}\t{file}")
        return 0
    try:
        install(args.host, args.project.resolve(), args.synapse_root.resolve(), shell=args.shell)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"{HOSTS[args.host]}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
