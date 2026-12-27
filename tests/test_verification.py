"""Contract for declaration, evidence provenance, incomplete runs and stale data."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_integrity import file_link, link_directory
from test_store import DATE, invoke, write_fixture
from verification import catalog


class VerificationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)
        self.src = self.project / "policy.py"
        self.src.write_bytes(b"old")
        self.test = self.project / "test_policy.py"
        self.test.write_bytes(b"# case")
        write_fixture(self.project, "rec_a", applies_to=["policy.py"], verified_by=["paths"])
        write_fixture(self.project, "rec_b", applies_to=["policy.py"], verified_by=["paths"])
        self.manifest = self.project / ".synapse/checks.json"
        self.record = dict(id="paths", scenario="Resolve paths", environments=["win", "mac"],
                           test="test_policy.py::case")
        self.catalog([self.record])

    def catalog(self, items):
        self.manifest.write_text(json.dumps({"version": 1, "checks": items}), encoding="utf8")

    def plan(self, data=None, *, error=False, inputs=("--paths", "policy.py")):
        args = ["impact", *inputs, "--as-of", DATE]
        if data is not None:
            args += ["--results", "-"]
        proc = invoke(self.project, *args, data=json.dumps(data).encode() if data is not None else None)
        if error:
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def receipt(self):
        return {"version": 1, "plan_id": self.plan()["plan_id"], "results": [
            dict(check="paths", environment=env, status="passed", evidence="CI job " + env)
            for env in ("win", "mac")]}

    def test_per_environment_merge_and_skip(self):
        plan = self.plan()
        item, = plan["checks"]
        self.assertEqual(item["decisions"], ["rec_a", "rec_b"])
        self.assertEqual(len(plan["gaps"]), 2)
        report = self.receipt()
        self.assertEqual(self.plan(report)["state"], "reported_pass")
        for state in ("skipped", "failed"):
            report["results"][0]["status"] = state
            output = self.plan(report)
            self.assertEqual(output["state"], "open")
            gap, = output["gaps"]
            self.assertEqual((gap["code"], gap["environment"]), (state, "win"))

    def test_stale_results_not_reused(self):
        for file in (self.src, self.test):
            results = self.receipt()
            file.write_bytes(b"new")
            p = self.plan(results)
            self.assertEqual(p["state"], "open")
            self.assertIn("stale_results", {g["code"] for g in p["gaps"]})

    def test_symbol_and_matched_scope_retargeting_invalidates_pass(self):
        def bind(pattern, symbol):
            write_fixture(self.project, "rec_a", applies_to=[pattern], symbols=[symbol], verified_by=["paths"])

        bind("*.py", "module:a")
        for pattern, symbol in (("*.py", "module:b"), ("policy.py", "module:b")):
            receipt = self.receipt()
            self.assertEqual(self.plan(receipt)["state"], "reported_pass")
            bind(pattern, symbol)
            self.assertIn(dict(code="stale_results"), self.plan(receipt)["gaps"])
        write_fixture(self.project, "rec_current", supersedes=["rec_a"], verified_by=["paths"])
        receipt = self.receipt()
        bind("policy.py", "module:c")
        self.assertIn(dict(code="stale_results"), self.plan(receipt)["gaps"])

    def test_source_doc_pointer_and_bytes_bound_without_evidence_link(self):
        def bind(name):
            write_fixture(self.project, "rec_a", body="", applies_to=["policy.py"],
                          source_doc=name + "#Rule", verified_by=["paths"])

        text = "# Rule\nSame paragraph.\n\nOther text.\n"
        for name in ("a.md", "b.md"):
            (self.project / name).write_text(text, encoding="utf8")
        bind("a.md")
        receipt = self.receipt()
        bind("b.md")
        self.assertIn(dict(code="stale_results"), self.plan(receipt)["gaps"])
        receipt = self.receipt()
        (self.project / "b.md").write_text(text + "Extra bytes.", encoding="utf8")
        self.assertIn(dict(code="stale_results"), self.plan(receipt)["gaps"])

    def test_non_authoritative_suggestions_do_not_invalidate_pass(self):
        receipt = self.receipt()
        (self.project / "policy.spec.py").write_bytes(b"hint")
        plan = self.plan(receipt)
        self.assertIn("policy.spec.py", {hint["test"] for hint in plan["candidates"]})
        self.assertEqual(plan["state"], "reported_pass")

    def test_stale_results_on_clean_checkout_leave_an_open_gap(self):
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        self.src.unlink()
        self.test.unlink()
        self.assertEqual(self.plan(inputs=())["state"], "no_changes")
        report = dict(version=1, plan_id="old", results=[dict(check="old", environment="linux", status="failed")])
        plan = self.plan(report, inputs=())
        self.assertEqual(plan["gaps"], [dict(code="stale_results")])
        self.assertEqual(plan["state"], "open")

    def test_unknown_source_cannot_close_a_plan(self):
        self.src.unlink()
        report = self.receipt()
        output = self.plan(report)
        self.assertEqual(output["state"], "open")
        self.assertIn("source_missing", {gap["code"] for gap in output["gaps"]})

    def test_pure_symbol_query_cannot_certify_changed_source(self):
        write_fixture(self.project, "rec_symbol", applies_to=["policy.py", "config:RATE"], verified_by=["paths"])
        args = ("impact", "--symbols", "config:RATE")
        plan = json.loads(invoke(self.project, *args).stdout)
        report = dict(self.receipt(), plan_id=plan["plan_id"])
        self.src.write_bytes(b"edited")
        result = invoke(self.project, *args, "--results", "-", data=json.dumps(report).encode())
        checked = json.loads(result.stdout)
        self.assertEqual(checked["state"], "open")
        self.assertIn("source_unbound", {gap["code"] for gap in checked["gaps"]})

    def test_invalid_receipts_fail_closed(self):
        report = self.receipt()
        row = report["results"][0]
        for rows in ([row, row], [dict(row, environment="other")], [dict(row, check="absent")],
                     [dict(row, status="ignore")], [dict(row, evidence="")], [None]):
            self.plan(dict(report, results=rows), error=True)

    def test_malformed_receipts_rejected_even_when_stale_or_source_unbound(self):
        write_fixture(self.project, "rec_sym", applies_to=["module:key"], verified_by=["paths"])
        row = dict(check="paths", environment="win", status="passed", evidence="job")
        for inputs in (("--symbols", "module:key"), ("--paths", "policy.py")):
            plan_id = self.plan(inputs=inputs)["plan_id"] if inputs[0] == "--symbols" else "stale"
            for rows in ([row, row], [dict(row, extra=True)], [dict(row, status="ok")],
                         [dict(row, evidence=" ")], [dict(check="paths", environment="win", status="passed")],
                         [dict(row, check=[])], [dict(row, environment="")]):
                with self.subTest(inputs=inputs, rows=rows):
                    report = dict(version=1, plan_id=plan_id, results=rows)
                    self.plan(report, inputs=inputs, error=True)

    def test_catalog_rejects_linked_file_and_parent(self):
        target = self.manifest.rename(self.project / "local.json")
        with file_link(self.manifest, target):
            with self.assertRaisesRegex(ValueError, "without links"):
                catalog(self.project)
        self.manifest.unlink()
        target.rename(self.manifest)
        directory = self.manifest.parent.rename(self.project / "metadata")
        link_directory(self.manifest.parent, directory)
        with self.assertRaisesRegex(ValueError, "without links"):
            catalog(self.project)

    def test_invalid_declarations_rejected(self):
        for checks in ([self.record] * 2, [dict(self.record, test="../a")],
                       [dict(self.record, environments=[])], [dict(self.record, command="unknown")]):
            self.catalog(checks)
            self.plan(error=True)

    def test_unknown_or_missing_test_cannot_retire_a_decision(self):
        args = ("remember", "--id", "rec_new", "--title", "New", "--rule", "Keep.", "--why", "Risk",
                "--verify", "Run.", "--evidence", "policy.py", "--supersedes", "rec_a",
                "--verified-by", "paths")
        self.test.unlink()
        rejected = invoke(self.project, *args)
        self.assertIn(b"test_missing", rejected.stderr)
        self.assertEqual(rejected.returncode, 1)
        self.assertFalse((self.project / ".synapse/records/rec_new.md").exists())

    def test_stale_declaration_and_malformed_unicode(self):
        receipt = self.receipt()
        self.catalog([dict(self.record, scenario="Updated")])
        self.assertIn("stale_results", {g["code"] for g in self.plan(receipt)["gaps"]})
        self.catalog([dict(self.record, scenario=chr(0xD800))])
        self.assertIn(b"catalog_invalid", invoke(self.project, "check").stderr)
        self.plan(error=True)

    def test_missing_target_cannot_be_covered(self):
        self.test.unlink()
        health = invoke(self.project, "check")
        self.assertIn(b"test_missing", health.stderr)
        self.assertEqual(health.returncode, 1)
        self.assertIn("test_missing", {g["code"] for g in self.plan(self.receipt())["gaps"]})
        self.catalog([])
        self.assertIn(b"unknown_check", invoke(self.project, "check").stderr)
        self.assertIn("unknown_check", {g["code"] for g in self.plan()["gaps"]})

    def test_manual_and_declared_receipts(self):
        self.record.pop("test")
        self.catalog([self.record])
        self.assertEqual(self.plan()["checks"][0]["kind"], "manual")
        self.assertEqual(self.plan(self.receipt())["state"], "reported_pass")
        args = ("remember", "--id", "rec_demo", "--title", "Hold", "--rule", "Keep.", "--why", "Risk",
                "--verify", "Run.", "--evidence", "policy.py", "--applies-to", "policy.py",
                "--symbols", "module:auth", "--verified-by")
        self.assertEqual(invoke(self.project, *args, "missing").returncode, 1)
        proc = invoke(self.project, *args, "paths")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("rec_demo", self.plan()["checks"][0]["decisions"])
