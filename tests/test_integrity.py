"""Integrity checks at record, filesystem and scope boundaries."""

import os
import stat
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_store import BODY, DATE, EVIDENCE, fields, invoke, record_path, write_fixture

from model import Invalid, Record, applies, parse, section_values, serialize, source_rule
from store import RECORDS, check, load, project_files, remember


def link_directory(link, target):
    if os.name == "nt":
        # Junctions work without the Windows symbolic link privilege.
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True, timeout=10)
    else:
        link.symlink_to(target, target_is_directory=True)


@contextmanager
def file_link(link, target):
    try:
        link.symlink_to(target)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        # Unprivileged Windows hosts can still exercise the file reparse-point guard.
        link.write_bytes(target.read_bytes() if target.exists() else b"")
        real_lstat = Path.lstat
        info = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)

        def lstat(path):
            return info if path == link else real_lstat(path)

        with patch.object(Path, "lstat", lstat):
            yield
    else:
        yield


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "project"
        self.project.mkdir()
        self.outside = Path(tmp.name) / "other"
        self.outside.mkdir()

    def test_storage_directories_must_not_be_links(self):
        target = write_fixture(self.outside, "rec_external")
        original = target.read_bytes()
        for directory in (RECORDS.parent, RECORDS):
            with self.subTest(directory=directory):
                project = self.project / directory.name
                link = project / directory
                link.parent.mkdir(parents=True)
                link_directory(link, self.outside / directory)
                records, issues = load(project)
                self.assertFalse(records)
                self.assertTrue(issues)
                with self.assertRaises(ValueError):
                    remember(project, fields("rec_write"), BODY)
                self.assertEqual(target.read_bytes(), original)
                self.assertFalse(record_path(self.outside, "rec_write").exists())
                self.assertFalse((self.outside / ".synapse/.lock").exists())

    def test_record_and_lock_file_symlinks_are_rejected_even_when_dangling(self):
        target = write_fixture(self.outside, "rec_external")
        for relative in (RECORDS / target.name, RECORDS.parent / ".lock"):
            for destination in (target, self.outside / "missing"):
                with self.subTest(relative=relative, destination=destination.name):
                    project = self.project / (relative.name + destination.name)
                    (project / RECORDS).mkdir(parents=True)
                    with file_link(project / relative, destination):
                        records, issues = load(project)
                        self.assertFalse(records)
                        self.assertIn("without links", issues[0].reason)
                        with self.assertRaisesRegex(ValueError, "without links"):
                            remember(project, fields("rec_write"), BODY)
                        self.assertFalse((self.outside / "missing").exists())

    def test_noncanonical_extension_cannot_be_overwritten(self):
        path = write_fixture(self.project, "rec_guard")
        alias = path.rename(path.with_suffix(".MD"))
        original = alias.read_bytes()
        self.assertIn("filename_mismatch", {issue.code for issue in check(self.project, DATE)})
        for replace in (False, True):
            with self.assertRaisesRegex(ValueError, "filename_mismatch"):
                remember(self.project, fields("rec_guard", title="Changed"), BODY, replace)
            self.assertEqual(alias.read_bytes(), original)
            self.assertEqual([p.name for p in alias.parent.iterdir()], [alias.name])

    def test_concurrent_unlocked_create_cannot_be_clobbered(self):
        path = record_path(self.project, "rec_race")
        path.parent.mkdir(parents=True)

        def competing_create(record):
            path.write_bytes(b"other author's work")
            return serialize(record)

        with patch("store.serialize", side_effect=competing_create):
            with self.assertRaises((FileExistsError, ValueError)):
                remember(self.project, fields("rec_race"), BODY)
        self.assertEqual(path.read_bytes(), b"other author's work")
        self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_storage_is_rechecked_after_candidate_preparation(self):
        path = record_path(self.project, "rec_race")
        path.parent.mkdir(parents=True)

        def swap_directory(record):
            path.parent.rmdir()
            link_directory(path.parent, self.outside)
            return serialize(record)

        with patch("store.serialize", side_effect=swap_directory):
            with self.assertRaisesRegex(ValueError, "without links"):
                remember(self.project, fields("rec_race"), BODY)
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_replace_needs_existing_id_and_retains_omitted_metadata(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            remember(self.project, fields("rec_absent"), BODY, replace=True)
        self.assertFalse(record_path(self.project, "rec_absent").exists())
        for status in ("expired", "draft"):
            name = f"rec_{status}"
            data = fields(name, status=status, valid_until=DATE, applies_to=["src/"], tags=["payment"],
                          verified_by=["check_1", "check-2"], symbols=["module:refundAmount"])
            remember(self.project, data, BODY)
            remember(self.project, {"id": name, "title": "Changed"}, BODY, replace=True)
            parsed = load(self.project)[0][name].data
            self.assertEqual({key: parsed[key] for key in data}, dict(data, title="Changed"))
            remember(self.project, {"id": name, "tags": [], "verified_by": []}, BODY, replace=True)
            parsed = load(self.project)[0][name].data
            self.assertEqual((parsed["tags"], parsed["verified_by"]), ([], []))

    def test_default_status_and_evidence_and_publish_validation(self):
        data = {"id": "rec_proof", "title": "Require evidence"}
        with self.assertRaisesRegex(Invalid, "published records require evidence"):
            remember(self.project, data, BODY)
        remember(self.project, dict(data, status="draft"), BODY)
        old = record_path(self.project, "rec_proof").read_bytes()
        publish = dict(data, status="active", evidence=[EVIDENCE, "proof.md#Decision"])
        with self.assertRaisesRegex(ValueError, "evidence_missing"):
            remember(self.project, publish, BODY, replace=True)
        self.assertEqual(record_path(self.project, "rec_proof").read_bytes(), old)
        (self.project / "proof.md").write_text("## Decision\n\nDone.", encoding="utf-8")
        remember(self.project, publish, BODY, replace=True)
        remember(self.project, {"id": "rec_doc", "title": "ADR", "source_doc": "proof.md#Decision"}, "")
        doc = load(self.project)[0]["rec_doc"].data
        self.assertEqual((doc["status"], doc["evidence"]), ("active", ["proof.md#Decision"]))

    def test_metadata_only_cli_edit_keeps_optional_source_notes(self):
        (self.project / "proof.md").write_text("## Decision\n\nDone.", encoding="utf-8")
        pointer = "proof.md#Decision"
        notes = "\n## Why\n\nAvoid lost updates.\n\n## Verify\n\nRead back.\n"
        data = fields("rec_doc", status="expired", source_doc=pointer, evidence=[EVIDENCE, pointer])
        remember(self.project, data, notes)
        for options in ((), ("--from-doc", pointer)):
            run = invoke(self.project, "remember", "--id", "rec_doc", "--replace", "--title", "New", *options)
            self.assertEqual(run.returncode, 0, run.stderr)
            record = load(self.project)[0]["rec_doc"]
            self.assertEqual(record.body, notes)
            self.assertEqual(record.data["status"], "expired")
            self.assertEqual(record.data["evidence"], data["evidence"])
            self.assertEqual(record.data["source_doc"], pointer)

    def test_partial_source_note_edits_keep_the_other_section(self):
        (self.project / "adr.md").write_text("## Policy\n\nKeep.\n\n## Other\n\nChange.", encoding="utf-8")
        command = ("remember", "--id", "rec_a")
        source = ("--from-doc", "adr.md#Policy")
        original = "Test original.\n\n~~~md\n## Why\n~~~"
        created = invoke(self.project, *command, "--title", "ADR", *source, "--why", "Reason", "--verify", original)
        self.assertEqual(created.returncode, 0, created.stderr)
        for args, expected in (
            (("--why", "Changed"), [("Why", "Changed"), ("Verify", original)]),
            ((*source, "--verify", "New test"), [("Why", "Changed"), ("Verify", "New test")]),
            (("--from-doc", "adr.md#Other", "--why", "Other reason"), [("Why", "Other reason")]),
        ):
            with self.subTest(args=args):
                run = invoke(self.project, *command, "--replace", *args)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(section_values(load(self.project)[0]["rec_a"].body), expected)

    def test_complete_inline_replacement_can_retire_an_adr_pointer(self):
        (self.project / "adr.md").write_text("## Policy\n\nApproved.", encoding="utf-8")
        remember(self.project, fields("rec_doc", source_doc="adr.md#Policy"), "")
        args = ("remember", "--id", "rec_doc", "--replace", "--rule", "Inline",
                "--why", "Review", "--verify", "Check", "--evidence", EVIDENCE)
        self.assertNotEqual(invoke(self.project, *args, "--from-doc", "adr.md#Policy").returncode, 0)
        run = invoke(self.project, *args)
        self.assertEqual(run.returncode, 0, run.stderr)
        record = load(self.project)[0]["rec_doc"]
        self.assertNotIn("source_doc", record.data)
        self.assertEqual(dict(section_values(record.body))["Rule"], "Inline")

    def test_partial_notes_cannot_hide_invalid_edits_or_bypass_card_validation(self):
        (self.project / "adr.md").write_text("## Policy\n\nKeep.", encoding="utf-8")
        notes = "\n## Why\n\nReason\n\n## Verify\n\nTest\n"
        data = fields("rec_doc", source_doc="adr.md#Policy")
        remember(self.project, data, notes)
        path = record_path(self.project, "rec_doc")
        before = path.read_bytes()
        for section in ("## Why\n\nDuplicate", "## Unknown\n\nExtra", "~~~md", "Row\n" * 24):
            with self.subTest(section=section):
                with self.assertRaises(Invalid):
                    remember(self.project, {"id": "rec_doc"}, f"\n## Why\n\nChanged\n\n{section}\n", replace=True)
                self.assertEqual(path.read_bytes(), before)
        remember(self.project, fields("rec_card"), BODY)
        with self.assertRaises(Invalid):
            remember(self.project, {"id": "rec_card"}, "\n## Why\n\nChanged\n", replace=True)

    def test_linked_evidence_is_checked_before_publication(self):
        (self.outside / "proof.md").write_text("## Decision\n\nDone.", encoding="utf-8")
        link_directory(self.project / "docs", self.outside)
        with self.assertRaisesRegex(ValueError, "evidence_missing"):
            remember(self.project, fields("rec_external", evidence=["docs/proof.md"]), BODY)
        self.assertFalse(record_path(self.project, "rec_external").exists())

    def test_self_source_cannot_replace_its_own_heading(self):
        path = write_fixture(self.project, "rec_self")
        old = path.read_bytes()
        source = path.relative_to(self.project).as_posix() + "#Rule"
        with self.assertRaisesRegex(ValueError, "source_doc_invalid"):
            remember(self.project, fields("rec_self", source_doc=source), "", replace=True)
        self.assertEqual(path.read_bytes(), old)

    def test_comment_blocks_and_fake_headings_are_not_source_paragraphs(self):
        doc = self.project / "adr.md"
        doc.write_text("## Decision\n<!-- owner -->\n<!--\n## Decision\nignore\n-->\n"
                       "~~~html\n<!--\n~~~\n\nKeep the invoice.\n", encoding="utf-8")
        self.assertEqual(source_rule(self.project, "adr.md#Decision"), "Keep the invoice.")
        doc.write_text("## Decision\n\n<!-- To be written. -->\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "no paragraph"):
            source_rule(self.project, "adr.md#Decision")

    def test_no_silent_rule_truncation_and_no_conflicting_source(self):
        data = fields("rec_one", created=DATE, updated=DATE)
        for heading in ("# Title", "## Exceptions", "Exceptions\n----", "##"):
            with self.subTest(heading=heading):
                body = BODY.replace("Retain evidence.", f"Keep.\n\n{heading}\n\nUnless waived.")
                with self.assertRaisesRegex(Invalid, "heading"):
                    parse(serialize(Record(data, body, "r.md", {})), "r.md")
        rule = "Retain.\n\n### Exceptions\n\n~~~\n## Example\n~~~"
        body = BODY.replace("Retain evidence.", rule)
        parsed = parse(serialize(Record(data, body, "r.md", {})), "r.md")
        self.assertEqual(dict(section_values(parsed.body))["Rule"], rule)
        with self.assertRaisesRegex(Invalid, "source_doc.*Rule"):
            parse(serialize(Record(dict(data, source_doc="adr.md#Decision"), BODY, "r.md", {})), "r.md")

    def test_check_ids_and_symbol_annotations_have_distinct_syntax(self):
        data = fields("rec_one", created=DATE, updated=DATE, applies_to=["src/"])
        for invalid in (dict(verified_by=["id", "id"]), dict(verified_by=["Foo"]),
                        dict(verified_by=["1foo"]), dict(verified_by=["a.b"]),
                        dict(symbols=["refundAmount"]), dict(symbols=["module:*"]),
                        dict(symbols=["module:amount"], applies_to=["module:billing"])):
            with self.subTest(invalid=invalid):
                record = Record(dict(data, **invalid), BODY, "r.md", {})
                with self.assertRaisesRegex(Invalid, "verified_by|symbols"):
                    parse(serialize(record), "r.md")

    def test_exact_scope_check_does_not_walk_and_preserves_case(self):
        (self.project / "src").mkdir()
        (self.project / "src/pay.py").touch()
        write_fixture(self.project, "rec_one", applies_to=[r"src\pay.py", "src/Pay.py", "src/missing"])
        with patch("store.project_files", side_effect=AssertionError("unexpected tree walk")):
            issues = check(self.project, DATE)
        self.assertEqual([issue.code for issue in issues], ["applies_to_unmatched"] * 2)

    def test_repeated_globs_are_normalized_once_outside_the_file_loop(self):
        for name in ("rec_one", "rec_two"):
            write_fixture(self.project, name, applies_to=[r"src\**\*.py"])
        files = [f"docs/{i}.md" for i in range(100)] + ["src/pay.py"]
        with patch("store.applies", wraps=applies) as normalize, patch("store.project_files", return_value=files):
            self.assertEqual(check(self.project, DATE), [])
        self.assertEqual(normalize.call_count, 1)

    def test_scope_checks_exclude_linked_trees(self):
        (self.outside / "test_payment.py").touch()
        link_directory(self.project / "src", self.outside)
        write_fixture(self.project, "rec_one", applies_to=["src/test_payment.py", "src/*.py"])
        self.assertNotIn("src/test_payment.py", project_files(self.project))
        self.assertEqual([issue.code for issue in check(self.project, DATE)], ["applies_to_unmatched"] * 2)

    def test_markdown_extraction_edge_cases_and_stray_source_body(self):
        doc = self.project / "adr.md"
        doc.write_text("## Decision\n\n- example item\n  continuation of example\n\n"
                       "Apply tax. <!-- note\ninternal comment\n-->\n", encoding="utf-8")
        self.assertEqual(source_rule(self.project, "adr.md#Decision"), "Apply tax.")
        doc.write_text("## Decision\n\n```inline``` must stay prose.\n", encoding="utf-8")
        self.assertEqual(source_rule(self.project, "adr.md#Decision"), "```inline``` must stay prose.")
        doc.write_text("## Decision\n\n<!-- c --> ## Decision\n\nKeep.\n", encoding="utf-8")
        self.assertEqual(source_rule(self.project, "adr.md#Decision"), "Keep.")
        with self.assertRaisesRegex(Invalid, "before section heading"):
            remember(self.project, fields("rec_stray", source_doc="adr.md#Decision"), "\nStray body\n")
        # Initial ADR creation with an unclosed fence in Why must not swallow Verify.
        unclosed = invoke(self.project, "remember", "--id", "rec_fence", "--title", "Fence",
                          "--from-doc", "adr.md#Decision", "--why", "Reason\n~~~md", "--verify", "Check")
        self.assertEqual(unclosed.returncode, 1)
        self.assertFalse(record_path(self.project, "rec_fence").exists())

    def test_concurrent_replace_aborts_on_external_edit_and_glob_has_no_redos(self):
        import time
        from store import path_matches

        remember(self.project, fields("rec_edit"), BODY)
        path = record_path(self.project, "rec_edit")

        def external_edit(record):
            path.write_text(path.read_text(encoding="utf-8").replace("Run checks.", "Editor verify."),
                            encoding="utf-8", newline="\n")
            return serialize(record)

        with patch("store.serialize", side_effect=external_edit):
            with self.assertRaisesRegex(ValueError, "changed during replacement"):
                remember(self.project, {"id": "rec_edit", "title": "CLI title"}, BODY, replace=True)
        self.assertIn("Editor verify.", path.read_text(encoding="utf-8"))
        t0 = time.perf_counter()
        self.assertFalse(path_matches("a*" * 30 + "b", "a" * 40 + "c"))
        self.assertLess(time.perf_counter() - t0, 0.1)


if __name__ == "__main__":
    unittest.main()
