import ast
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "synapse-graph-memory"
PACKAGE = SKILL.with_suffix(".skill")
ADAPTER = ROOT / "adapters/install_adapter.py"
BUILDER = ROOT / "scripts/build_dist.py"
HOSTS = {
    "codex": "AGENTS.md",
    "claude-code": "CLAUDE.md",
    "gemini-cli": "GEMINI.md",
    "cursor": ".cursor/rules/synapse.mdc",
}
BEGIN, END = b"<!-- synapse:begin -->", b"<!-- synapse:end -->"
BOM = b"\xef\xbb\xbf"
DATE = "2026-06-15"
CORE = {"model.py", "recall.py", "store.py", "synapse.py", "changes.py", "impact.py", "verification.py"}


def run(*args, cwd=ROOT, data=None):
    return subprocess.run([str(arg) for arg in args], cwd=cwd, input=data, capture_output=True,
                          timeout=30)


def python(*args, **kwargs):
    return run(sys.executable, *args, **kwargs)


def sandbox(target):
    shutil.copytree(SKILL, target / SKILL.name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ADAPTER.parent, target / "adapters", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("LICENSE", "NOTICE"):
        shutil.copyfile(ROOT / name, target / name)
    path = target / "scripts" / BUILDER.name
    path.parent.mkdir()
    shutil.copyfile(BUILDER, path)
    return path


def physical_lines(path):
    data = path.read_bytes()
    return data.count(b"\n") + bool(data and not data.endswith(b"\n"))


class DistributionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="synapse 验收 ")
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name).resolve()

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))

    def install(self, host, project, skill=SKILL):
        return python(ADAPTER, host, "--project", project, "--synapse-root", skill, cwd=self.temp)

    def test_four_host_install_update_idempotence_and_legacy_bytes(self):
        from test_integrity import link_directory

        result = python(ADAPTER, "list")
        self.assert_ok(result)
        self.assertEqual(dict(line.split("\t") for line in result.stdout.decode().splitlines()), HOSTS)
        alternate = self.temp / "alternate 技能" / "scripts" / "synapse.py"
        alternate.parent.mkdir(parents=True)
        shutil.copyfile(SKILL / "scripts/synapse.py", alternate)
        real_root = self.temp / "real-hosts"
        real_root.mkdir()
        alias_root = self.temp / "alias-hosts"
        link_directory(alias_root, real_root)
        for host, filename in HOSTS.items():
            with self.subTest(host=host):
                project = real_root / host
                project.mkdir()
                aliased = alias_root / host
                target = project / filename
                original_user = "用户规则\r\n\r\n".encode()
                if host != "cursor":
                    target.write_bytes(BOM + original_user)
                for legacy in ("meta/mod_payment.md", "MEMORY_MAP.md", ".claude/settings.json", "index.sqlite"):
                    file = project / legacy
                    file.parent.mkdir(exist_ok=True)
                    file.write_bytes(legacy.encode())
                self.assert_ok(self.install(host, aliased))
                first = target.read_bytes()
                self.assertIn(BEGIN, first)
                self.assertIn(END, first)
                self.assertIn(b'--project "."', first)
                self.assertNotIn(project.as_posix().encode(), first)
                self.assertNotIn(aliased.as_posix().encode(), first)
                for path in (sys.executable, SKILL / "scripts/synapse.py"):
                    quoted = f'"{Path(path).as_posix()}"'.encode()
                    self.assertIn(quoted, first)
                if os.name == "nt":
                    if host == "claude-code":
                        self.assertNotIn(b'& "', first)
                    else:
                        self.assertIn(b'& "', first)
                self.assert_ok(self.install(host, project))
                self.assertEqual(first, target.read_bytes())
                if host != "cursor":
                    self.assertTrue(first.startswith(BOM + original_user))
                else:
                    self.assertTrue(first.startswith(b"---\n"))
                # Preserve user-authored bytes on both sides of the managed block.
                before = first.removeprefix(BOM).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                custom = BOM + before + "保留结尾\r\n".encode()
                target.write_bytes(custom)
                self.assert_ok(self.install(host, aliased, alternate.parents[1]))
                updated = target.read_bytes()
                self.assertEqual(updated.split(BEGIN)[0], custom.split(BEGIN)[0])
                self.assertEqual(updated.split(END)[1], custom.split(END)[1])
                self.assertIn(alternate.as_posix().encode(), updated)
                self.assertNotIn(b"\n", updated.replace(b"\r\n", b""))
                self.assert_ok(self.install(host, project, alternate.parents[1]))
                self.assertEqual(updated, target.read_bytes())
                for legacy in ("meta/mod_payment.md", "MEMORY_MAP.md", ".claude/settings.json", "index.sqlite"):
                    self.assertEqual((project / legacy).read_bytes(), legacy.encode())

    def test_adapter_refuses_marker_conflicts_and_cursor_user_rules(self):
        for host, filename in HOSTS.items():
            target = self.temp / host / filename
            target.parent.mkdir(parents=True)
            examples = (BEGIN, END, b"\n".join((END, BEGIN)), b"\n".join((BEGIN, BEGIN, END)),
                        b"<!-- synapse:begin")
            if host == "cursor":
                examples += (b"---\nalwaysApply: false\n---\n\nMy own rule.\n",)
            for original in examples:
                with self.subTest(host=host, original=original):
                    target.write_bytes(BOM + original)
                    result = self.install(host, self.temp / host)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(target.read_bytes(), BOM + original)

    def test_adapter_rejects_redirected_cursor_directory(self):
        from test_integrity import link_directory

        project = self.temp / "project"
        project.mkdir()
        outside = self.temp / "elsewhere"
        outside.mkdir()
        link_directory(project / ".cursor", outside)
        result = self.install("cursor", project)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(list(outside.iterdir()))

    def test_adapter_refuses_resurrecting_deleted_file_and_supports_windows_sh(self):
        import importlib.util
        from unittest.mock import patch

        spec = importlib.util.spec_from_file_location("install_adapter", ADAPTER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        project = self.temp / "delete-race"
        project.mkdir()
        target = project / "AGENTS.md"
        target.write_bytes(b"local rules\n")
        real_template = mod.template

        def delete_during_render(*args, **kwargs):
            target.unlink()
            return real_template(*args, **kwargs)

        with patch.object(mod, "template", side_effect=delete_during_render):
            with self.assertRaisesRegex(ValueError, "changed or removed"):
                mod.install("codex", project, SKILL)
        self.assertFalse(target.exists())
        if os.name == "nt":
            sh_project = self.temp / "win-sh"
            sh_project.mkdir()
            self.assert_ok(self.install("claude-code", sh_project))
            lines = (sh_project / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
            prefix = next(l for l in lines if '--query "feature or symbol"' in l).split(" recall ", 1)[0]
            self.assertFalse(prefix.startswith("& "))
            cmd_run = subprocess.run(f"{prefix} check", shell=True, cwd=sh_project,
                                     capture_output=True, timeout=30)
            self.assert_ok(cmd_run)
            bash = shutil.which("bash") or (
                r"C:\Program Files\Git\bin\bash.exe" if Path(r"C:\Program Files\Git\bin\bash.exe").is_file() else None
            )
            if bash:
                bash_run = run(bash, "-c", f"{prefix} check", cwd=sh_project)
                self.assert_ok(bash_run)

    def test_committed_package_runs_outside_project_with_unicode_and_spaces(self):
        project = self.temp / "仓库 路径"
        project.mkdir()
        skill_dir = self.temp / "解包 技能"
        with ZipFile(PACKAGE) as archive:
            archive.extractall(skill_dir)
        skill = skill_dir / SKILL.name
        self.assert_ok(python(skill / "adapters/install_adapter.py", "codex", "--project", project,
                              cwd=self.temp))
        lines = (project / "AGENTS.md").read_text(encoding="utf-8").splitlines()
        installed = next(line for line in lines if '--query "feature or symbol"' in line)
        prefix = installed.split(" recall ", 1)[0]
        data = {"id": "rec_ledger", "title": "退款规则", "rule": "使用原始精度。",
                "why": "对账", "verify": "用三笔交易检查。", "applies_to": ["目录 空格/入口.ts"],
                "evidence": ["目录 空格/入口.ts"]}
        path = project / data["evidence"][0]
        path.parent.mkdir()
        path.write_text("export {};\n", encoding="utf-8")
        pipe = json.dumps(data, ensure_ascii=False).encode()
        base = (skill / "scripts/synapse.py", "--project", project)
        self.assert_ok(python(*base, "remember", "--json", "-", cwd=self.temp, data=pipe))
        if os.name == "nt":
            expression = ("[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
                          + prefix + ' recall --query "退款"')
            recalled = run("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                           expression, cwd=project)
        else:
            recalled = run(*shlex.split(prefix), "recall", "--query", "退款", cwd=project)
        self.assert_ok(recalled)
        self.assertEqual(json.loads(recalled.stdout)["rule"], "使用原始精度。")
        self.assert_ok(python(*base, "check", cwd=self.temp))
        planned = python(*base, "impact", "--paths", data["evidence"][0], cwd=self.temp)
        self.assert_ok(planned)
        self.assertEqual(json.loads(planned.stdout)["decisions"][0]["verify"], data["verify"])
        self.assertFalse((skill / "scripts/__pycache__").exists())

    def test_archive_check_refuses_member_drift_and_corruption_read_only(self):
        builder = sandbox(self.temp)
        result = self.temp / PACKAGE.name
        with ZipFile(PACKAGE) as original:
            members = [(name, original.read(name)) for name in original.namelist()]
        for variant, entries in {
            "missing": members[1:],
            "unexpected": members + [(f"{SKILL.name}/extra", b"x")],
            "duplicate": members + members[:1],
            "wrong root": [(name.split("/", 1)[1], data) for name, data in members],
            "byte drift": [(members[0][0], b"changed")] + members[1:],
            "damaged ZIP": None,
        }.items():
            with self.subTest(variant=variant):
                if entries is None:
                    result.write_bytes(b"invalid ZIP")
                else:
                    with warnings.catch_warnings(), ZipFile(result, "w") as archive:
                        warnings.filterwarnings("ignore", message="Duplicate name")
                        for name, data in entries:
                            archive.writestr(name, data)
                before = result.read_bytes()
                checked = python(builder, "--check", cwd=ROOT)
                self.assertNotEqual(checked.returncode, 0)
                self.assertIn(("unexpected" if variant == "wrong root" else
                               "not a zip file" if variant == "damaged ZIP" else variant).encode(),
                              checked.stderr.lower())
                self.assertEqual(result.read_bytes(), before)

    def rebuild_in_isolation(self):
        builder = sandbox(self.temp)
        archive = self.temp / PACKAGE.name
        self.assertFalse(archive.exists())
        self.assert_ok(python(builder, "--package", cwd=ROOT))
        self.assert_ok(python(builder, "--check", cwd=ROOT))
        original = archive.read_bytes()
        self.assert_ok(python(builder, "--package", cwd=ROOT))
        self.assertEqual(archive.read_bytes(), original)
        with ZipFile(archive) as rebuilt, ZipFile(PACKAGE) as committed:
            self.assertEqual(rebuilt.namelist(), committed.namelist())
            for member in rebuilt.namelist():
                self.assertEqual(rebuilt.read(member), committed.read(member))

    def test_tree_and_line_limits(self):
        root_files = {
            ".gitattributes", ".gitignore", ".markdownlint.json", "LICENSE", "NOTICE",
            "README.md", "README.zh-CN.md", "README.en.md", "RELEASE_NOTES.md", PACKAGE.name,
            "scripts/readme.html", "scripts/render_readme.py",
            *(f"docs/assets/{figure}{suffix}.png" for figure in ("banner", "architecture", "benchmark")
              for suffix in ("", ".en")),
            "adapters/install_adapter.py", "adapters/hosts/instructions.md",
            "adapters/hosts/cursor.mdc", "scripts/build_dist.py", "evals/tasks.jsonl", "evals/bench.py",
            "evals/impact_bench.py", "evals/long_task.jsonl", "evals/score_long_task.py",
            "docs/benchmark.md", "docs/superpowers/plans/2026-12-12-synapse-impact.md",
            "docs/superpowers/specs/2026-12-12-synapse-impact-design.md", "docs/impact.md",
            ".synapse/checks.json", ".synapse/records/rec_distribution.md",
            ".synapse/records/rec_paths.md", ".synapse/records/rec_recall.md",
        }
        fixture = "synapse-graph-memory/examples/ledger/"
        skill_files = {
            "synapse-graph-memory/SKILL.md",
            *(f"synapse-graph-memory/scripts/{name}" for name in CORE),
            f"{fixture}.synapse/checks.json",
            *(f"{fixture}src/{name}.ts" for name in ("ledger/close", "payment/refund")),
            *(f"{fixture}docs/{name}.md" for name in ("day-cut", "retry-v1", "retry-v2")),
            *(f"{fixture}.synapse/records/rec_{name}.md" for name in (
                "close", "cutoff", "promo", "retry_v1", "retry_v2", "retry_v3", "rounding")),
        }
        expected = root_files | skill_files | {
            *(f"tests/test_{name}.py" for name in (
                "model", "store", "recall", "distribution", "impact", "verification", "integrity")),
            *(f".github/workflows/{name}.yml" for name in ("test", "lint", "release")),
        }
        inventory = run("git", "ls-files", "-z")
        self.assert_ok(inventory)
        self.assertEqual(set(inventory.stdout.decode("utf-8").strip("\0").split("\0")), expected)
        with ZipFile(PACKAGE) as archive:
            embedded = {f"{SKILL.name}/{path}" for path in root_files
                        if path.startswith("adapters/") or path in ("LICENSE", "NOTICE")}
            self.assertCountEqual(archive.namelist(), skill_files | embedded)
        scripts = list((SKILL / "scripts").rglob("*.py"))
        # Keep the original memory engine budget and count the new planner separately.
        engine = {"model.py", "store.py", "recall.py", "synapse.py"}
        core = sum(physical_lines(p) for p in scripts if p.name in engine)
        self.assertLessEqual(core, 1200)
        self.assertLessEqual(sum(physical_lines(p) for p in scripts if p.name not in engine), 800)
        self.assertLessEqual(physical_lines(ADAPTER) + physical_lines(BUILDER), 300)
        spec = SKILL / "SKILL.md"
        self.assertLessEqual(physical_lines(spec), 120)
        for path in [*scripts, ADAPTER, BUILDER]:
            nodes = ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            for node in nodes:
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn((node.module or "").split(".")[0], {"tests", "evals"})
                elif isinstance(node, ast.Import):
                    self.assertFalse({item.name.split(".")[0] for item in node.names} & {"tests", "evals"})

    def test_readme_illustrations(self):
        self.assertEqual((ROOT / "README.md").read_bytes(), (ROOT / "README.zh-CN.md").read_bytes())
        for suffix in ("", ".en"):
            page = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
            for figure, height in (("banner", 800), ("architecture", 1236), ("benchmark", 1132)):
                path = f"docs/assets/{figure}{suffix}.png"
                with self.subTest(path=path):
                    self.assertIn(f'src="{path}"', page)
                    with (ROOT / path).open("rb") as image:
                        header = image.read(24)
                    self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
                    self.assertEqual(int.from_bytes(header[16:20], "big"), 2560)
                    self.assertEqual(int.from_bytes(header[20:24], "big"), height)

    def test_json_and_frontmatter_fixtures(self):
        self.assertIsInstance(json.loads((ROOT / ".markdownlint.json").read_bytes()), dict)
        tasks = [json.loads(line) for line in (ROOT / "evals/tasks.jsonl").read_bytes().splitlines()]
        self.assertTrue(tasks)
        self.assertEqual(len({task["id"] for task in tasks}), len(tasks))
        for task in tasks:
            self.assertIsInstance(task["active"], list)
            self.assertTrue(task.get("query") or task.get("paths"))
        _, metadata, _ = (SKILL / "SKILL.md").read_text(encoding="utf-8").split("---\n", 2)
        frontmatter = dict(line.split(": ", 1) for line in metadata.splitlines())
        self.assertEqual(frontmatter.keys(), {"name", "description"})
        self.assertEqual(frontmatter["name"], SKILL.name)
        self.assertTrue(frontmatter["description"])
        self.assert_ok(python(SKILL / "scripts/synapse.py", "--project", SKILL / "examples/ledger",
                              "check", "--as-of", DATE))
        # Validate long_task scorer rejects duplicate failed entries and unknown kinds.
        import importlib.util

        scorer_spec = importlib.util.spec_from_file_location("score_long_task", ROOT / "evals/score_long_task.py")
        scorer = importlib.util.module_from_spec(scorer_spec)
        scorer_spec.loader.exec_module(scorer)
        rows = [json.loads(line) for line in (ROOT / "evals/long_task.jsonl").read_text(encoding="utf-8").splitlines()]
        scorer.validate_rows(rows)
        dup = [dict(r) for r in rows]
        dup[0] = dict(dup[0], failed=dup[0]["failed"] + dup[0]["failed"])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            scorer.validate_rows(dup)
        bad_kind = [dict(r) for r in rows]
        bad_kind[-1] = dict(bad_kind[-1], kind="unknown_kind")
        with self.assertRaisesRegex(ValueError, "unknown kind"):
            scorer.validate_rows(bad_kind)


if __name__ == "__main__":
    unittest.main()
