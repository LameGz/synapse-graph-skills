import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_model import ROOT, SCRIPTS

from model import Record, parse, serialize
from store import RECORDS, project_lock, remember


CLI = SCRIPTS / "synapse.py"
DATE = "2026-06-15"
EVIDENCE = "https://example.com/issues/1"
BODY = "\n## Rule\n\nRetain evidence.\n\n## Why\n\nReview the history.\n\n## Verify\n\nRun checks.\n"


def fields(record_id, **kwargs):
    return dict({"id": record_id, "title": record_id, "status": "active", "evidence": [EVIDENCE]},
                **kwargs)


def command(project, *args):
    return [sys.executable, str(CLI), "--project", str(project), *args]


def invoke(project, *args, data=None):
    return subprocess.run(command(project, *args), cwd=ROOT, input=data, capture_output=True,
                          timeout=15)


def record_path(project, record_id):
    return project / RECORDS / f"{record_id}.md"


def write_fixture(project, record_id, *, filename=None, body=BODY, **kwargs):
    path = record_path(project, filename or record_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = fields(record_id, **kwargs)
    data.update(created=DATE, updated=DATE)
    path.write_text(serialize(Record(data, body, path.name, {})), encoding="utf-8", newline="\n")
    return path


class StoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)

    def assert_ok(self, run):
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8"))

    def race(self, ids, target=None):
        processes = []
        with project_lock(self.project):
            for record_id in ids:
                args = ["remember", "--id", record_id, "--title", record_id, "--rule", "Rule.",
                        "--why", "Why.", "--verify", "Verify.", "--evidence", EVIDENCE]
                if target is not None:
                    args += ["--supersedes", target]
                process = subprocess.Popen(command(self.project, *args), cwd=ROOT, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE)
                self.addCleanup(process.kill)
                processes.append(process)
        errors = [process.communicate(timeout=15)[1].decode("utf-8") for process in processes]
        self.assertEqual(sorted(process.returncode for process in processes), [0, 1], errors)
        return "\n".join(errors)

    def test_same_id_from_two_processes_has_one_winner(self):
        self.assertIn("already exists", self.race(["rec_one", "rec_one"]))
        self.assertEqual([path.name for path in (self.project / RECORDS).iterdir()], ["rec_one.md"])

    def test_two_published_successors_from_two_processes_have_one_winner(self):
        remember(self.project, fields("rec_old"), BODY)
        self.assertIn("supersedes_fork", self.race(["rec_one", "rec_two"], target="rec_old"))
        self.assertEqual(len(list((self.project / RECORDS).glob("*.md"))), 2)

    def test_replace_failure_and_new_successor_preserve_old_bytes(self):
        remember(self.project, fields("rec_old"), BODY)
        path = record_path(self.project, "rec_old")
        original = path.read_bytes()
        with patch("store.os.replace", side_effect=OSError("replace blocked")):
            with self.assertRaisesRegex(OSError, "replace blocked"):
                remember(self.project, fields("rec_old", title="Changed"), BODY, replace=True)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(path.parent.glob("*.tmp")), [])
        remember(self.project, fields("rec_new", supersedes=["rec_old"]), BODY)
        self.assertEqual(path.read_bytes(), original)
        self.assertNotIn(b"status: superseded", path.read_bytes())

    def test_replace_dates_and_published_edges(self):
        with patch("store.utc_today", return_value="2026-02-27"):
            remember(self.project, fields("rec_old"), BODY)
            remember(self.project, fields("rec_new", supersedes=["rec_old"]), BODY)
        path = record_path(self.project, "rec_new")
        original = path.read_bytes()
        with patch("store.utc_today", return_value="2026-03-05"):
            remember(self.project, fields("rec_new", supersedes=["rec_old"]), BODY, replace=True)
            self.assertEqual(path.read_bytes(), original)
            for kwargs in ({}, {"status": "draft", "supersedes": ["rec_old"]}):
                with self.assertRaisesRegex(ValueError, "published record"):
                    remember(self.project, fields("rec_new", **kwargs), BODY, replace=True)
                self.assertEqual(path.read_bytes(), original)
            remember(self.project, fields("rec_new", title="New", supersedes=["rec_old"]), BODY, replace=True)
        data = parse(path.read_text(encoding="utf-8"), str(path)).data
        self.assertEqual((data["created"], data["updated"]), ("2026-02-27", "2026-03-05"))

    def test_many_predecessors_and_invalid_edges(self):
        remember(self.project, fields("rec_a"), BODY)
        remember(self.project, fields("rec_b"), BODY)
        remember(self.project, fields("rec_draft", status="draft", supersedes=["rec_a"]), BODY)
        remember(self.project, fields("rec_c", supersedes=["rec_a", "rec_b"]), BODY)
        for supersedes, code in ((["rec_draft"], "supersedes_draft"),
                                 (["rec_bad"], "supersedes_cycle"),
                                 (["rec_absent"], "supersedes_missing")):
            with self.subTest(supersedes=supersedes):
                with self.assertRaisesRegex(ValueError, code):
                    remember(self.project, fields("rec_bad", supersedes=supersedes), BODY)
                self.assertFalse(record_path(self.project, "rec_bad").exists())
        with self.assertRaisesRegex(ValueError, "supersedes_cycle"):
            remember(self.project, fields("rec_a", supersedes=["rec_c"]), BODY, replace=True)

    def test_from_doc_validates_heading_and_reads_edits(self):
        adr = self.project / "设计 文档.md"
        pointer = f"{adr.name}#定案"
        for bad in ("# Other\n\nWrong heading.\n", "## 定案\n\n## Next\n\nWrong paragraph.\n",
                    "## 定案\n\nA.\n\n## 定案\n\nB.\n"):
            adr.write_text(bad, encoding="utf-8")
            run = invoke(self.project, "remember", "--id", "rec_adr", "--title", "设计",
                         "--from-doc", pointer)
            self.assertEqual(run.returncode, 1)
            self.assertIn(b"source_doc_invalid", run.stderr)
        adr.write_text("## 定案\n\n保留原规则。\n跨行。\n\n其余说明。\n", encoding="utf-8")
        args = ("remember", "--id", "rec_adr", "--title", "设计", "--from-doc", pointer)
        self.assert_ok(invoke(self.project, *args))
        path = record_path(self.project, "rec_adr")
        original = path.read_bytes()
        self.assertEqual(parse(original.decode("utf-8"), str(path)).data["evidence"], [pointer])
        for rule in ("保留原规则。\n跨行。", "已更新的规则。"):
            run = invoke(self.project, "recall", "--query", "设计")
            self.assert_ok(run)
            self.assertEqual(json.loads(run.stdout)["rule"], rule)
            self.assertNotIn("why", json.loads(run.stdout))
            adr.write_text("定案\n----\n\n已更新的规则。\n", encoding="utf-8")
        self.assertEqual(path.read_bytes(), original)

    def test_json_file_stdin_and_explicit_exclusion(self):
        data = {"id": "rec_json", "title": "JSON", "rule": "Retain.", "why": "History.",
                "verify": "Check.", "evidence": [EVIDENCE], "tags": ["配置"]}
        content = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.assert_ok(invoke(self.project, "remember", "--json", "-", data=content))
        path = self.project / "input.json"
        path.write_text(json.dumps(dict(data, id="rec_file")), encoding="utf-8")
        self.assert_ok(invoke(self.project, "remember", "--json", str(path)))
        run = invoke(self.project, "remember", "--json", "-", "--title", "other", data=content)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(b"mutually exclusive", run.stderr)

    def test_empty_and_legacy_only_projects_are_read_only(self):
        for args in (("recall", "--query", "payment"), ("check",)):
            run = invoke(self.project, *args)
            self.assert_ok(run)
            self.assertEqual(run.stdout, b"")
            self.assertFalse((self.project / ".synapse").exists())
        meta = self.project / "meta"
        meta.mkdir()
        (meta / "mod_payment.md").write_text("payment", encoding="utf-8")
        (self.project / "MEMORY_MAP.md").write_text("payment", encoding="utf-8")
        self.assertEqual(invoke(self.project, "recall", "--query", "payment").stdout, b"")
        self.assertFalse((self.project / ".synapse").exists())

    def test_replace_can_clear_valid_until_and_dedup_backslash_source_evidence(self):
        (self.project / "docs").mkdir()
        (self.project / "docs/adr.md").write_text("## Policy\n\nKeep.\n", encoding="utf-8")
        remember(self.project, fields("rec_exp", valid_until="2026-06-30"), BODY)
        self.assert_ok(invoke(self.project, "remember", "--id", "rec_exp", "--replace", "--valid-until", ""))
        cleared = parse(record_path(self.project, "rec_exp").read_text(encoding="utf-8"), "r.md").data
        self.assertNotIn("valid_until", cleared)
        remember(self.project, {"id": "rec_bs", "title": "BS", "source_doc": r"docs\adr.md#Policy",
                                "evidence": ["docs/adr.md#Policy"]}, "")
        bs = parse(record_path(self.project, "rec_bs").read_text(encoding="utf-8"), "r.md").data
        self.assertEqual(bs["evidence"], ["docs/adr.md#Policy"])


if __name__ == "__main__":
    unittest.main()
