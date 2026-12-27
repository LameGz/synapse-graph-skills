import json
import tempfile
import unittest
from pathlib import Path

from test_store import BODY, DATE, ROOT, invoke, write_fixture

from recall import encode, retrieve, words
from store import path_matches


LEDGER = ROOT / "synapse-graph-memory/examples/ledger"


def recall(project, *args, as_of=DATE):
    run = invoke(project, "recall", "--as-of", as_of, *args)
    if run.returncode:
        raise AssertionError(run.stderr.decode("utf-8"))
    return [json.loads(line) for line in run.stdout.splitlines()]


def ids(rows):
    return [row["id"] for row in rows]


class RecallTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)

    def test_ordinary_is_identical_across_modes(self):
        a = recall(LEDGER, "--query", "refundAmount")
        b = recall(LEDGER, "--query", "refundAmount", "--mode", "no-graph")
        self.assertEqual(a, b)
        self.assertEqual(ids(a), ["rec_rounding"])

    def test_zero_overlap_requires_applies_to(self):
        paths = ["src/payment/refund.ts"]
        baseline = retrieve(LEDGER, paths, "", DATE, use_applies=False, use_supersedes=False)
        scopes = retrieve(LEDGER, paths, "", DATE, use_applies=True, use_supersedes=False)
        self.assertEqual(ids([json.loads(baseline)]), ["rec_rounding"])
        rows = [json.loads(line) for line in scopes.splitlines()]
        self.assertEqual(ids(rows), ["rec_rounding", "rec_cutoff"])
        self.assertEqual(rows[1]["matched_via"], ["applies_to"])
        self.assertEqual(rows[1]["rule"], "Seal each batch at 23:00 UTC. Post later events to the following business day.")

    def test_glob_paths_and_exact_symbols(self):
        for pattern, path, expected in (
            ("src/pay.ts", "src/pay.ts", True), ("src/pay.ts", "src/pay.ts/child", False),
            ("src/", "src/deep/a.ts", True), ("src/", "src-more/a.ts", False),
            ("src/*", "src/deep/a.ts", False), ("src/**/a.ts", "src/a.ts", True),
            ("src/**/a.ts", "src/very/deep/a.ts", True), ("**/**/a.ts", "src/a.ts", True),
            ("src/**/deep/", "src/deep/nested/a.ts", True), ("src/A.ts", "src/a.ts", False),
        ):
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(path_matches(pattern, path), expected)
        write_fixture(self.project, "rec_scope", title="Scope", applies_to=[
            "config:REFUND_RETRY_MAX", "contract:Billing.Transfer", "module:billing", "src/**/*.ts"])
        self.assertEqual(ids(recall(self.project, "--paths", r"src\payment\a.ts")), ["rec_scope"])
        for query in ("Consider config:REFUND_RETRY_MAX.", "contract:Billing.Transfer", "module:billing"):
            self.assertEqual(ids(recall(self.project, "--query", query)), ["rec_scope"])
        for query in ("config:REFUND_RETRY_MAXIMUM", "REFUND_RETRY_MAX", "module:Billing", "xmodule:billing",
                      "module:billing.extra", "module:billing-extra", "contract:Billing.TransferMore"):
            self.assertEqual(recall(self.project, "--query", query), [])

    def test_retrieval_vocabulary_excludes_edges_evidence_and_filename(self):
        write_fixture(self.project, "rec_filenamehint", title="Decision",
                      applies_to=["scopehint"], evidence=["docs/evidencehint.md"], tags=["calibration"])
        write_fixture(self.project, "rec_edge", title="Another decision", supersedes=["rec_filenamehint"])
        for mode in ("no-graph", "mvg"):
            for word in ("scopehint", "evidencehint", "filenamehint"):
                self.assertEqual(recall(self.project, "--query", word, "--mode", mode), [])
        self.assertEqual(ids(recall(self.project, "--query", "calibration")), ["rec_edge"])
        self.assertTrue({"src/payment/refund.ts", "refund", "config:refund_retry_max", "refund_retry_max",
                         "retry", "refundamount", "退款", "款精", "精度", "甲"}
                        <= words(r"src\payment\refund.ts config:REFUND_RETRY_MAX refundAmount 退款精度 甲"))

    def test_transitive_redirection_uses_only_supersedes(self):
        old = retrieve(LEDGER, [], "LEGACY_REPLAY_QUOTA", DATE, use_applies=False, use_supersedes=False)
        new = retrieve(LEDGER, [], "LEGACY_REPLAY_QUOTA", DATE, use_applies=False, use_supersedes=True)
        self.assertEqual(json.loads(old)["id"], "rec_retry_v1")
        row = json.loads(new)
        self.assertEqual(row["id"], "rec_retry_v3")
        self.assertEqual(row["redirected_from"], ["rec_retry_v1"])
        self.assertIn("durable worker", row["rule"])

    def test_expired_entry_redirects_and_draft_never_shadows(self):
        write_fixture(self.project, "rec_old", title="Antique keyword", status="expired")
        write_fixture(self.project, "rec_new", title="Live guard", supersedes=["rec_old"])
        write_fixture(self.project, "rec_draft", title="Proposal", status="draft", supersedes=["rec_new"])
        self.assertEqual(ids(recall(self.project, "--query", "Antique")), ["rec_new"])
        self.assertEqual(ids(recall(self.project, "--query", "guard")), ["rec_new"])
        self.assertEqual(recall(self.project, "--query", "Proposal"), [])

    def test_terminal_expiration_never_revives_ancestors(self):
        row, = recall(LEDGER, "--query", "LEGACY_REPLAY_QUOTA", as_of="2026-07-01")
        self.assertEqual(row, {"id": "rec_retry_v3", "title": "Durable queue handoff",
                               "kind": "expired_notice", "valid_until": "2026-06-30",
                               "redirected_from": ["rec_retry_v1"]})
        self.assertEqual(ids(recall(LEDGER, "--query", "PROMO_RESERVE")), ["rec_promo"])
        after, = recall(LEDGER, "--query", "PROMO_RESERVE", as_of="2026-06-16")
        self.assertEqual(after["kind"], "expired_notice")
        self.assertNotIn("rule", after)
        self.assertEqual(recall(LEDGER, "--query", "PROMO_RESERVE", "--mode", "no-graph",
                                as_of="2026-06-16"), [])

    def test_sort_dedup_and_match_reasons(self):
        for name in ("rec_a", "rec_b", "rec_c"):
            write_fixture(self.project, name, title="Cherry", applies_to=["src/file.ts"])
        write_fixture(self.project, "rec_d", title="Cherry berry", supersedes=["rec_a", "rec_b"])
        write_fixture(self.project, "rec_expired", title="Cherry berry", status="expired",
                      applies_to=["src/file.ts"])
        rows = recall(self.project, "--query", "Cherry berry", "--paths", "src/file.ts", "--limit", "5",
                      "--budget-tokens", "2000")
        self.assertEqual(ids(rows), ["rec_d", "rec_c", "rec_expired"])
        self.assertEqual(rows[0]["redirected_from"], ["rec_a", "rec_b"])
        self.assertEqual(rows[0]["matched_via"], ["applies_to", "lexical"])
        self.assertEqual(rows[-1]["status"], "expired")
        one = recall(self.project, "--query", "Cherry berry", "--paths", "src/file.ts", "--limit", "1")
        self.assertEqual(ids(one), ["rec_d"])

    def test_utf8_byte_budget_drops_why_and_evidence_then_skips_whole_row(self):
        rule = '退款时保持原"精度"。' * 30
        body = BODY.replace("Retain evidence.", rule).replace("Review the history.", "解释。" * 80)
        write_fixture(self.project, "rec_long", title="退款甲", applies_to=["src/x.ts"], body=body,
                      evidence=["docs/源.md", "https://example.com/" + "b" * 150])
        write_fixture(self.project, "rec_short", title="退款乙")
        args = ("recall", "--query", "退款", "--paths", "src/x.ts")
        full = invoke(self.project, *args, "--budget-tokens", "7000")
        rows = [json.loads(line) for line in full.stdout.splitlines()]
        self.assertEqual(ids(rows), ["rec_long", "rec_short"])
        no_why = {key: value for key, value in rows[0].items() if key != "why"}
        minimal = dict(no_why, evidence=no_why["evidence"][:1])
        for budget, expected in (
            (0, b""), (1, b""), (len(encode(rows[1])), encode(rows[1])),
            (len(encode(no_why)), encode(no_why)), (len(encode(minimal)), encode(minimal)),
        ):
            run = invoke(self.project, *args, "--budget-tokens", str(budget))
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertLessEqual(len(run.stdout), budget)
            self.assertEqual(run.stdout, expected)
            for line in run.stdout.splitlines():
                row = json.loads(line)
                if row["id"] == "rec_long":
                    self.assertEqual(row["rule"], rule)

    def test_check_reports_all_diagnostic_codes_and_recall_errors(self):
        write_fixture(self.project, "rec_malformed").write_bytes(b"\x80")
        write_fixture(self.project, "rec_dup")
        write_fixture(self.project, "rec_dup", filename="rec_wrong")
        write_fixture(self.project, "rec_ghost", supersedes=["rec_missing"])
        write_fixture(self.project, "rec_loopa", supersedes=["rec_loopb"])
        write_fixture(self.project, "rec_loopb", supersedes=["rec_loopa"])
        write_fixture(self.project, "rec_parent")
        write_fixture(self.project, "rec_childa", supersedes=["rec_parent"])
        write_fixture(self.project, "rec_childb", status="expired", supersedes=["rec_parent"])
        write_fixture(self.project, "rec_draft", status="draft")
        write_fixture(self.project, "rec_oops", supersedes=["rec_draft"])
        write_fixture(self.project, "rec_source", body="", source_doc="missing.md#Title", evidence=["missing.md#Title"])
        write_fixture(self.project, "rec_scope", applies_to=["src/*.ts", ".git/proof", ".synapse/hidden.ts"])
        write_fixture(self.project, "rec_overdue", valid_until="2026-06-01")
        for hidden in (".git/proof", ".synapse/hidden.ts"):
            path = self.project / hidden
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"hidden")
        run = invoke(self.project, "check", "--as-of", DATE)
        self.assertEqual(run.returncode, 1)
        diagnostics = run.stderr.decode("utf-8").splitlines()
        codes = {line.split(": ", 2)[1] for line in diagnostics}
        self.assertEqual(codes, {
            "format", "duplicate_id", "filename_mismatch", "supersedes_missing", "supersedes_cycle",
            "supersedes_fork", "supersedes_draft", "source_doc_invalid", "evidence_missing",
            "applies_to_unmatched", "active_overdue",
        })
        self.assertEqual(sum(": applies_to_unmatched: " in line for line in diagnostics), 3)
        self.assertEqual(run.stdout, b"")
        denied = invoke(self.project, "recall", "--query", "nothing", "--mode", "no-graph")
        self.assertEqual(denied.returncode, 1)
        self.assertEqual(denied.stdout, b"")
        self.assertIn(b"rec_malformed.md", denied.stderr)

    def test_check_ignores_obsolete_paths_and_symbol_scopes(self):
        write_fixture(self.project, "rec_old", valid_until="2026-01-01", applies_to=["removed/**"])
        write_fixture(self.project, "rec_new", supersedes=["rec_old"], applies_to=["module:funds", "src/**/ok.ts"])
        write_fixture(self.project, "rec_expired", status="expired", applies_to=["absent/**"])
        path = self.project / "src/ok.ts"
        path.parent.mkdir()
        path.write_bytes(b"export default {};\n")
        ok = invoke(self.project, "check", "--as-of", DATE)
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_recall_path_dedup_directory_rejection_symbol_isolation_and_scaling(self):
        import time

        bad = invoke(LEDGER, "recall", "--paths", "src/", "--as-of", DATE)
        self.assertEqual(bad.returncode, 1)
        self.assertIn(b"expected a file path", bad.stderr)
        # On examples/ledger, querying refundReceiptId on refund.ts must not leak refundAmount via path stem.
        self.assertEqual(recall(LEDGER, "--paths", "src/payment/refund.ts", "--query", "module:refundReceiptId"), [])
        # Duplicate path spellings must stay a single file for symbol narrowing.
        self.assertEqual(
            recall(LEDGER, "--paths", "src/payment/refund.ts", "./src/payment/refund.ts",
                   "--query", "module:refundReceiptId"),
            [],
        )
        # Multi-generation inherited scope must still respect intermediate symbol narrowing.
        write_fixture(self.project, "rec_v1", applies_to=["src/"])
        write_fixture(self.project, "rec_v2", supersedes=["rec_v1"], applies_to=["src/pay.ts"],
                      symbols=["module:price"])
        write_fixture(self.project, "rec_v3", supersedes=["rec_v2"])
        self.assertEqual(recall(self.project, "--paths", "src/pay.ts", "--query", "module:receipt"), [])
        self.assertEqual(ids(recall(self.project, "--paths", "src/pay.ts", "--query", "module:price")), ["rec_v3"])
        # Linear tokenization on continuous Chinese prose and non-CJK Unicode words.
        self.assertTrue({"café", "テスト", "결제"} <= words("café テスト 결제"))
        t0 = time.perf_counter()
        terms = words("零头结算规则验证边界" * 500)
        self.assertLess(time.perf_counter() - t0, 0.25)
        self.assertIn("零头", terms)


if __name__ == "__main__":
    unittest.main()
