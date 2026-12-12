"""End-to-end change selection. Only the Git tests need a repository."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_store import BODY, DATE, invoke, write_fixture


class ImpactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)

    def file(self, path, content="data"):
        target = self.project / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(content, encoding="utf-8")
        return target

    def plan(self, *args):
        p = invoke(self.project, "impact", "--as-of", DATE, *args)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_symbol_scope_and_no_lexical_noise(self):
        write_fixture(self.project, "rec_price", applies_to=["src/**/refund.ts"], symbols=["module:amount"])
        write_fixture(self.project, "rec_file", applies_to=["src/"])
        write_fixture(self.project, "rec_noise", title="refund.ts")
        broad = self.plan("--paths", "src/refund.ts")
        self.assertEqual({d["id"] for d in broad["decisions"]}, {"rec_price", "rec_file"})
        specific = self.plan("--paths", "src/refund.ts", "--symbols", "module:receipt")
        self.assertEqual([d["id"] for d in specific["decisions"]], ["rec_file"])
        self.assertEqual(specific["decisions"][0]["verify"], "Run checks.")
        self.assertIn("unmapped_decision", {gap["code"] for gap in specific["gaps"]})

    def test_successor_chain_explained_and_expiry_safe(self):
        write_fixture(self.project, "rec_old", applies_to=["contract:Rate", "src/rate.py"],
                      verified_by=["old"])
        write_fixture(self.project, "rec_mid", supersedes=["rec_old"])
        write_fixture(self.project, "rec_live", supersedes=["rec_mid"], valid_until=DATE)
        write_fixture(self.project, "rec_draft", status="draft", supersedes=["rec_live"])
        p = self.plan("--paths", "src/rate.py", "--symbols", "contract:Rate")
        row, = p["decisions"]
        self.assertEqual(row["id"], "rec_live")
        self.assertEqual(row["matches"][0]["chain"], ["rec_old", "rec_mid", "rec_live"])
        self.assertEqual(len(row["matches"]), 2)
        self.assertEqual(p["checks"], [])
        expired = self.plan("--symbols", "contract:Rate", "--as-of", "2026-06-16")
        self.assertFalse(expired["decisions"])
        self.assertIn("expired", {g["code"] for g in expired["gaps"]})
        self.assertNotIn("Retain evidence.", json.dumps(expired))

    def test_empty_project_names_are_hints_only(self):
        self.file("tests/test_widget.py")
        self.file("web/cart.spec.ts")
        p = self.plan("--paths", "pkg/widget.py", "web/cart.ts", "db/change.sql")
        self.assertEqual({t["test"] for t in p["candidates"]}, {"tests/test_widget.py", "web/cart.spec.ts"})
        self.assertEqual(p["checks"], [])
        self.assertEqual(p["state"], "open")
        self.assertEqual(p["ci_policy"], "keep_full_suite")
        self.assertEqual(len([g for g in p["gaps"] if g["code"] == "unmapped_path"]), 3)
        self.assertFalse((self.project / ".synapse").exists())

    def test_full_plan_independent_of_byte_budget(self):
        for i in range(5):
            write_fixture(self.project, "rec_" + str(i), applies_to=["app.py"],
                          body=BODY.replace("Retain evidence.", "完整规则。" * 120))
        p = self.plan("--paths", "app.py")
        self.assertEqual(len(p["decisions"]), 5)
        self.assertTrue(all(row["rule"].endswith("完整规则。") for row in p["decisions"]))

    def test_unpaired_symbols_do_not_silence_other_changed_files(self):
        write_fixture(self.project, "rec_one", applies_to=["one.ts"], symbols=["module:one"])
        write_fixture(self.project, "rec_two", applies_to=["two.ts"], symbols=["module:two"])
        p = self.plan("--paths", "one.ts", "two.ts", "--symbols", "module:one")
        self.assertEqual([d["id"] for d in p["decisions"]], ["rec_one", "rec_two"])
        self.assertIn("ambiguous_symbols", {g["code"] for g in p["gaps"]})

    def test_record_cannot_accidentally_pair_symbols_with_unrelated_files(self):
        write_fixture(self.project, "rec_cross", applies_to=["one.ts", "two.ts"],
                      symbols=["module:one", "module:two"])
        invalid = invoke(self.project, "impact", "--paths", "one.ts", "--symbols", "module:two")
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn(b"symbols", invalid.stderr)

    def test_first_commit_can_be_planned_without_history(self):
        self.git("init", "-q")
        self.file("staged.py")
        self.git("add", "staged.py")
        self.file("pending.py")
        p = self.plan("--history", "5")
        self.assertEqual(p["paths"], ["pending.py", "staged.py"])
        self.assertFalse(p["candidates"])

    def test_current_symbol_filter_wins_over_a_retired_broad_scope(self):
        write_fixture(self.project, "rec_before", applies_to=["src/"])
        write_fixture(self.project, "rec_after", applies_to=["src/pay.ts"], symbols=["module:price"],
                      supersedes=["rec_before"])
        unrelated = self.plan("--paths", "src/pay.ts", "--symbols", "module:receipt")
        self.assertFalse(unrelated["decisions"])
        recalled = invoke(self.project, "recall", "--paths", "src/pay.ts", "--query", "module:receipt")
        self.assertEqual(recalled.returncode, 0, recalled.stderr)
        self.assertFalse(recalled.stdout)
        renamed = self.plan("--paths", "src/old.ts")
        self.assertEqual(renamed["decisions"][0]["id"], "rec_after")

    def test_recall_opt_in_and_chinese_symbol_boundaries(self):
        write_fixture(self.project, "rec_one", applies_to=["config:RATE"])
        result = invoke(self.project, "recall", "--query", "修改config:RATE时", "--include-verify")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["verify"], "Run checks.")
        self.assertFalse(invoke(self.project, "recall", "--query", "why unknownQwerty").stdout)
        self.assertFalse(invoke(self.project, "recall", "--query", "Zconfig:RATE").stdout)

    def test_invalid_query_and_non_repo_are_diagnostic(self):
        for args in ((), ("--paths", "../file"), ("--symbols", "NotAKey"),
                     ("--paths", "x", "--base", "HEAD")):
            p = invoke(self.project, "impact", *args)
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn(b"Traceback", p.stderr)

    def git(self, *args):
        subprocess.run(["git", "-c", "user.email=tests@example.org", "-c", "user.name=Test",
                        "-c", "commit.gpgsign=false", *args], cwd=self.project,
                       check=True, capture_output=True, timeout=20)

    def test_git_working_tree_and_history(self):
        self.git("init", "-q")
        self.file("src/繁 体.ts")
        self.file("tests/payment.test.ts")
        self.file("src/a.ts")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.assertEqual(self.plan()["state"], "no_changes")
        self.git("mv", "src/a.ts", "src/b.ts")
        self.file("src/繁 体.ts", "changed")
        self.file("src/new.ts")
        p = self.plan("--base", "HEAD", "--history", "10")
        self.assertEqual(p["paths"], sorted(["src/繁 体.ts", "src/new.ts", "src/a.ts", "src/b.ts"]))
        self.assertTrue(any(c["basis"] == "cochange" and c["test"] == "tests/payment.test.ts"
                            for c in p["candidates"]))
        self.assertEqual(self.plan()["paths"], p["paths"])
        invalid = invoke(self.project, "impact", "--base", "--bad")
        self.assertNotEqual(invalid.returncode, 0)

    def test_git_file_to_directory_keeps_the_old_path(self):
        self.git("init", "-q")
        original = self.file("module")
        self.git("add", "module")
        self.git("commit", "-qm", "baseline")
        original.unlink()
        self.file("module/index.js")
        plan = self.plan()
        self.assertEqual(plan["paths"], ["module", "module/index.js"])
        self.assertIn({"code": "source_deleted", "path": "module"}, plan["gaps"])
