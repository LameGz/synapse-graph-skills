"""End-to-end change selection. Only the Git tests need a repository."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_store import BODY, DATE, invoke, write_fixture
from changes import git, normalize, test_stem as stem_for_test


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

    def plan(self, *args, receipt=None):
        data = None
        if receipt is not None:
            args = (*args, "--results", "-")
            data = json.dumps(receipt).encode()
        p = invoke(self.project, "impact", "--as-of", DATE, *args, data=data)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_repeated_flags_and_recall_budget_alias(self):
        for name in ("a", "b", "c"):
            write_fixture(self.project, "rec_" + name, applies_to=[name + ".py"])
        paths = ("--paths", "a.py", "b.py", "--paths", "c.py")
        p = self.plan(*paths, "--symbols", "module:a", "module:b", "--symbols", "module:c")
        self.assertEqual(p["paths"], ["a.py", "b.py", "c.py"])
        self.assertEqual(p["symbols"], ["module:a", "module:b", "module:c"])
        for flag in ("--budget-bytes", "--budget-tokens"):
            run = invoke(self.project, "recall", *paths, flag, "4096")
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual({json.loads(line)["id"] for line in run.stdout.splitlines()},
                             {"rec_a", "rec_b", "rec_c"})
            self.assertEqual(invoke(self.project, "recall", *paths, flag, "0").stdout, b"")

    def test_source_notes_cannot_swallow_the_next_section(self):
        self.file("adr.md", "# Decision\nKeep evidence.")
        args = ("remember", "--id", "rec_doc", "--title", "ADR", "--from-doc", "adr.md#Decision")
        for opening, closing in (("~~~md", ""), ("<!--", ""), ("~~~md", "~~~"), ("<!--", "-->")):
            with self.subTest(opening=opening, closing=closing):
                run = invoke(self.project, *args, "--why", "Risk\n" + opening, "--verify", "Run it.\n" + closing)
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertFalse((self.project / ".synapse/records/rec_doc.md").exists())
        valid = invoke(self.project, *args, "--why", "~~~md\n## Why\n~~~", "--verify", "Run it.")
        self.assertEqual(valid.returncode, 0, valid.stderr)

    def test_grouped_symbols_do_not_preserve_retired_coverage(self):
        self.file("f.py")
        write_fixture(self.project, "rec_old", applies_to=["f.py"], symbols=["module:old"])
        write_fixture(self.project, "rec_new", applies_to=["f.py"], symbols=["module:new"],
                      supersedes=["rec_old"])
        p = self.plan("--paths", "f.py", "--symbols", "module:old", "module:new")
        self.assertEqual([g for g in p["gaps"] if g["code"] == "unmapped_symbol"],
                         [dict(code="unmapped_symbol", symbol="module:old")])
        self.assertEqual([m["chain"] for m in p["decisions"][0]["matches"]], [["rec_new"]])
        for scope in (dict(applies_to=["f.py"], symbols=["module:old", "module:new"]),
                      dict(applies_to=["module:old"])):
            with self.subTest(scope=scope):
                write_fixture(self.project, "rec_old", **scope)
                p = self.plan("--paths", "f.py", "--symbols", "module:old", "--symbols", "module:new")
                self.assertEqual([g["symbol"] for g in p["gaps"] if g["code"] == "unmapped_symbol"],
                                 ["module:old"])

    def test_latest_overlapping_filter_survives_scopeless_successors(self):
        write_fixture(self.project, "rec_v1", applies_to=["src/"])
        write_fixture(self.project, "rec_v2", applies_to=["src/pay.ts"], symbols=["module:price"],
                      supersedes=["rec_v1"])
        write_fixture(self.project, "rec_v3", supersedes=["rec_v2"])
        args = ("--paths", "src/pay.ts", "--symbols")
        self.assertFalse(self.plan(*args, "module:other")["decisions"])
        matched = self.plan(*args, "module:price")
        self.assertEqual([d["id"] for d in matched["decisions"]], ["rec_v3"])
        self.assertNotIn("unmapped_symbol", {g["code"] for g in matched["gaps"]})
        other = self.plan("--paths", "src/else.ts", "--symbols", "module:other")
        self.assertEqual(other["decisions"][0]["id"], "rec_v3")

    def test_normalized_scopes_match_once(self):
        write_fixture(self.project, "rec_a", applies_to=["src/a.ts", "./src/a.ts", r"src\a.ts"])
        p = self.plan("--paths", r"src\a.ts")
        match, = p["decisions"][0]["matches"]
        self.assertEqual(match["pattern"], "src/a.ts")

    def test_explicit_case_alias_is_missing_even_if_it_resolves(self):
        self.file("src/f.py")
        write_fixture(self.project, "rec_any", applies_to=["**/*.py"])
        for alias in ("src/F.py", "SRC/f.py"):
            p = self.plan("--paths", alias)
            self.assertIn(dict(code="source_missing", path=alias), p["gaps"])
        self.assertNotIn("source_missing", {g["code"] for g in self.plan("--paths", "src/f.py")["gaps"]})

    def test_test_stems_exclude_support_and_documentation(self):
        self.assertEqual(stem_for_test("web/CartSpecs.ts"), "cart")
        for name in ("conftest.py", "__init__.py", "README", "README.rst", "readme.en.md",
                     "test_notes.md", "model.spec.json", "data.txt", "data.yml", "data.yaml"):
            with self.subTest(name=name):
                self.assertIsNone(stem_for_test("tests/" + name))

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
        self.assertNotIn("staged_worktree_diff", {gap["code"] for gap in p["gaps"]})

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

    def baseline(self, path="f.py"):
        self.git("init", "-q")
        self.file(path)
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")

    def test_git_case_only_rename_keeps_deletion(self):
        self.baseline()
        self.git("mv", "-f", "f.py", "F.py")
        for args in ((), ("--base", "HEAD")):
            p = self.plan(*args)
            self.assertEqual(p["paths"], ["F.py", "f.py"])
            self.assertIn(dict(code="source_deleted", path="f.py"), p["gaps"])
            self.assertNotIn("staged_worktree_diff", {g["code"] for g in p["gaps"]})

    def test_nested_repo_alone_and_next_to_normal_files(self):
        self.baseline()
        self.git("init", "-q", "vendor")
        self.file("vendor/lib.py")
        self.git("-C", "vendor", "add", ".")
        self.git("-C", "vendor", "commit", "-qm", "initial")
        p = self.plan()
        self.assertEqual(p["state"], "open")
        self.assertIn(dict(code="nested_repo", path="vendor/"), p["gaps"])
        self.file("f.py", "updated")
        self.assertEqual(self.plan()["paths"], ["f.py"])

    def test_submodule_tracks_checked_out_commit(self):
        self.git("init", "-q", "lib")
        self.file("lib/code.py")
        self.git("-C", "lib", "add", ".")
        self.git("-C", "lib", "commit", "-qm", "first")
        self.file(".gitmodules", '[submodule "lib"]\n\tpath = lib\n\turl = ./lib\n')
        self.baseline()
        ids = set()
        for version in ("second", "third"):
            self.file("lib/code.py", version)
            self.git("-C", "lib", "commit", "-qam", version)
            p = self.plan()
            self.assertEqual(p["paths"], ["lib"])
            self.assertEqual(p["state"], "open")
            self.assertIn("submodule_changed", {g["code"] for g in p["gaps"]})
            self.assertNotIn("source_deleted", {g["code"] for g in p["gaps"]})
            ids.add(p["plan_id"])
        self.assertEqual(len(ids), 2)

    def test_staged_edit_reverted_in_worktree_is_still_planned(self):
        self.baseline()
        ids = set()
        for text in ("staged", "new index"):
            self.file("f.py", text)
            self.git("add", "f.py")
            self.file("f.py")
            p = self.plan()
            self.assertEqual(p["paths"], ["f.py"])
            self.assertEqual(p["state"], "open")
            self.assertIn("staged_worktree_diff", {g["code"] for g in p["gaps"]})
            ids.add(p["plan_id"])
        self.assertEqual(len(ids), 2)
        self.git("restore", "--worktree", "f.py")
        staged = self.plan()
        self.assertEqual(staged["paths"], ["f.py"])
        self.assertNotIn("staged_worktree_diff", {g["code"] for g in staged["gaps"]})

    def test_index_only_edit_invalidates_a_passing_worktree_receipt(self):
        write_fixture(self.project, "rec_f", applies_to=["f.py"], verified_by=["review"])
        check = dict(id="review", scenario="Inspect f", environments=["local"])
        self.file(".synapse/checks.json", json.dumps(dict(version=1, checks=[check])))
        self.baseline()
        self.file("f.py", "worktree")
        result = dict(check="review", environment="local", status="passed", evidence="reviewed")
        report = dict(version=1, plan_id=self.plan()["plan_id"], results=[result])
        self.assertEqual(self.plan(receipt=report)["state"], "reported_pass")
        self.file("f.py", "different index bytes")
        self.git("add", "f.py")
        self.file("f.py", "worktree")
        for args in ((), ("--base", "HEAD"), ("--paths", "f.py")):
            with self.subTest(args=args):
                p = self.plan(*args, receipt=report)
                self.assertEqual(p["state"], "open")
                self.assertTrue({"stale_results", "staged_worktree_diff"} <= {g["code"] for g in p["gaps"]})
                refreshed = dict(report, plan_id=p["plan_id"])
                self.assertEqual(self.plan(*args, receipt=refreshed)["state"], "open")

    def test_git_metadata_and_ignored_hints_do_not_pollute_plans(self):
        self.file(".gitignore", "tests/test_f.py\n")
        self.file(".synapse/tracked.json")
        self.baseline()
        self.file(".synapse/tracked.json", "changed")
        self.file(".synapse/untracked.md")
        self.assertEqual(self.plan()["state"], "no_changes")
        self.file("f.py", "changed")
        p = self.plan()
        self.file("tests/test_f.py")
        ignored = self.plan()
        self.assertEqual(ignored["paths"], ["f.py"])
        self.assertFalse(ignored["candidates"])
        self.assertEqual(p["plan_id"], ignored["plan_id"])
        self.file("tests/f.spec.py")
        explicit = self.plan("--paths", "f.py")
        self.assertEqual([h["test"] for h in explicit["candidates"]], ["tests/f.spec.py"])
        self.assertEqual(explicit["plan_id"], p["plan_id"])

    @unittest.skipIf(os.name == "nt", "literal backslash filenames require POSIX")
    def test_git_preserves_literal_backslash_filenames(self):
        self.baseline("src/file.py")
        self.file("src/file.py", "changed")
        literal = self.file(r"src\file.py", "different")
        p = self.plan()
        self.assertEqual(p["paths"], ["src/file.py", r"src\file.py"])
        literal.write_bytes(b"edited")
        self.assertNotEqual(p["plan_id"], self.plan()["plan_id"])

    def test_git_posix_path_identity_before_filesystem_lookup(self):
        self.git("init", "-q")

        def listing(project, *args, **kwargs):
            if "--others" in args:
                return "src/file.py\0src\\file.py\0"
            return git(project, *args, **kwargs)

        with patch("changes.os") as platform, patch("changes.git", side_effect=listing):
            platform.name = "posix"
            paths, _, _ = normalize(self.project, [], [], None)
        self.assertEqual(paths, ["src/file.py", r"src\file.py"])

    def test_git_invalid_utf8_is_diagnostic(self):
        raw = subprocess.CompletedProcess(["git"], 0, stdout=b"bad-\xff.py\0")
        with patch("changes.subprocess.run", return_value=raw):
            with self.assertRaisesRegex(ValueError, "UTF-8"):
                git(self.project, "ls-files")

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
        default = self.plan()
        self.assertEqual(default["paths"], p["paths"])
        self.assertNotIn("staged_worktree_diff", {g["code"] for g in default["gaps"]})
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

    def test_standalone_symbol_key_survives_non_overlapping_narrowing(self):
        self.file("src/pay.ts")
        write_fixture(self.project, "rec_old", applies_to=["config:LEGACY_KEY"])
        write_fixture(self.project, "rec_new", supersedes=["rec_old"],
                      applies_to=["src/other.ts"], symbols=["module:price"])
        plan = self.plan("--paths", "src/pay.ts", "--symbols", "config:LEGACY_KEY")
        self.assertEqual([d["id"] for d in plan["decisions"]], ["rec_new"])
        self.assertEqual(plan["decisions"][0]["matches"],
                         [{"symbol": "config:LEGACY_KEY", "chain": ["rec_old", "rec_new"]}])
        self.assertNotIn("unmapped_symbol", {g["code"] for g in plan["gaps"]})
