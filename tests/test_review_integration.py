"""Versioned report and CLI contract for the local product review."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.audit_ios_a_side import Auditor, RULE_ORDER, main, markdown_report


class ReviewIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.app = self.base / "App"
        self.app.mkdir()
        self.output = self.base / "Output"
        self.source = self.app / "Garden.swift"
        self.source.write_text('Text("Scan a barcode")\nText("Compare harvest records")\nText("Export a PDF")\n')
        (self.app / "App.xcconfig").write_text("PRODUCT_BUNDLE_IDENTIFIER = sample.orchard;\n")

    def cli(self, *args, output=None):
        cmd = [str(self.app), "--format", "both", "--no-compare-gitlab",
               "--output-dir", str(output or self.output), *map(str, args)]
        with patch("scripts.audit_ios_a_side.ensure_latest", return_value=False), \
                patch("socket.socket", side_effect=AssertionError("unexpected network")), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main(cmd)

    def check(self, report):
        self.assertEqual(report["schema_version"], "2.0")
        self.assertEqual(len(RULE_ORDER), 23)
        self.assertEqual(tuple(row["id"] for row in report["findings"]), RULE_ORDER)
        self.assertEqual(sum(report["summary"].values()), 23)
        index = RULE_ORDER.index("REVIEW-001")+1
        row = report["findings"][index]
        self.assertEqual(row["id"], "REVIEW-002")
        self.assertEqual([d["clause"] for d in row["details"]], ["5.6","4.3(a)","4.3(b)"])
        return row

    def test_default_has_one_row_and_no_implicit_reference(self):
        (self.base / "OtherApp").mkdir()
        before = set(self.app.iterdir())
        audit = Auditor(self.app).run()
        row = self.check(audit.report())
        self.assertEqual(row["status"], "NOT_VERIFIABLE")
        self.assertIn("无独立对照", row["actual"])
        self.assertFalse(row["details"][1]["comparisons"])
        self.assertNotIn("REVIEW-002", markdown_report(audit.report(only_failures=True)))
        self.assertEqual(before, set(self.app.iterdir()))

    def test_without_peers_the_audit_does_not_fingerprint_assets_or_source_windows(self):
        assets = self.app / "Assets.xcassets"
        assets.mkdir()
        (assets / "art.png").write_bytes(b"x" * 5000)
        with patch("scripts.product_review.inventory.digest") as digest, \
                patch("scripts.product_review.peers._index") as index:
            self.check(Auditor(self.app).run().report())
        digest.assert_not_called()
        index.assert_not_called()

    def test_payment_warning_carries_relative_evidence(self):
        self.source.write_text('import StoreKit\nButton("Apple Pay") { checkout() }\n'
                               'func checkout() async { try await product.purchase(); wallet.credit(20) }')
        report = Auditor(self.app).run().report()
        row = self.check(report)
        self.assertEqual(row["status"], "WARN")
        self.assertIn("购买文案", row["actual"])
        self.assertIn("Garden.swift:2", markdown_report(report))
        self.assertTrue(all({"path","line","excerpt"} <= set(e) for e in row["evidence"]))
        self.assertNotIn(str(self.base), json.dumps(row))

    def test_cli_explicit_materials_and_redacted_history(self):
        peer = self.base / "Other"
        peer.mkdir()
        (peer / "Other.xcconfig").write_text("PRODUCT_BUNDLE_IDENTIFIER = sample.garden;\n")
        (peer / "Screen.swift").write_text(self.source.read_text())
        desc = self.base / "submitted.txt"
        desc.write_text("Scan your fruit barcode, compare the harvest and export a PDF for printing.")
        listing = self.base / "market.txt"
        listing.write_text("Scan a code, compare weekly yields and export a record.")
        feedback = self.app / "description.txt"
        feedback.write_text("4.3 被拒 截图\nprivate-phrase dating")
        self.assertEqual(self.cli("--peer", peer, "--peer", peer, "--feedback", feedback,
                                  "--description", desc, "--listing", listing, "--listing", listing), 1)
        raw = (self.output / "ios-aside-review.json").read_text()
        md = (self.output / "ios-aside-review.md").read_text()
        row = self.check(json.loads(raw))
        self.assertEqual(row["status"], "WARN")
        self.assertEqual(row["details"][2]["status"], "WARN")
        self.assertEqual(len(row["details"][1]["comparisons"]), 1)
        self.assertEqual(row["coverage"]["descriptions"], 1)
        self.assertEqual([e["label"] for e in row["history"]], ["4.3", "截图需人工核对"])
        self.assertIn("不推定", md)
        self.assertIn("同类描述对照", md)
        self.assertNotIn("private-phrase", raw + md)
        self.assertNotIn(str(self.base), raw + md)

    def test_invalid_reference_inputs_do_not_write(self):
        peer = self.base / "Peer"
        peer.mkdir()
        empty = self.base / "empty.txt"
        empty.touch()
        for args in [("--peer", self.app), ("--peer", self.base), ("--peer", self.source),
                     ("--listing", peer), ("--description", empty), ("--feedback", self.base/"absent.txt"),
                     ("--description", empty, "--listing", empty)]:
            with self.subTest(args=args):
                self.assertEqual(self.cli(*args), 2)
                self.assertFalse(self.output.exists())
        self.assertEqual(self.cli("--peer", peer, output=peer/"out"), 2)
        self.assertFalse((peer/"out").exists())

    def test_feedback_never_enters_description_via_reference_or_alias(self):
        feedback = self.app / "history.txt"
        feedback.write_text("4.3(b) private-phrase dating")
        (self.app / "description.txt").symlink_to(feedback)
        (self.app / "config.json").write_text(json.dumps({"description_file": feedback.name}))
        self.assertEqual(self.cli("--feedback", feedback), 1)
        raw = (self.output / "ios-aside-review.json").read_text()
        md = (self.output / "ios-aside-review.md").read_text()
        self.assertNotIn("private-phrase", raw + md)
        meta = next(r for r in json.loads(raw)["findings"] if r["id"] == "META-001")
        self.assertEqual(meta["status"], "NOT_VERIFIABLE")

    def test_feedback_is_not_overwritten_by_report(self):
        self.output.mkdir()
        feedback = self.output / "ios-aside-review.md"
        feedback.write_text("4.3 prior feedback")
        self.assertEqual(self.cli("--feedback", feedback), 2)
        self.assertEqual(feedback.read_text(), "4.3 prior feedback")
        self.assertFalse((self.output / "ios-aside-review.json").exists())

    def test_missing_rule_placeholder_is_renderable(self):
        self.assertIn("REVIEW-002", markdown_report(Auditor(self.app).report()))

    def test_ignored_paths_do_not_contribute_evidence(self):
        extra = self.app / "Library"
        extra.mkdir()
        (extra/"Example.swift").write_text('Text("Rate us to get credits")')
        self.assertEqual(self.check(Auditor(self.app).run().report())["status"], "WARN")
        quiet = self.check(Auditor(self.app, {"ignored_paths":["Library"]}).run().report())
        self.assertEqual(quiet["status"], "NOT_VERIFIABLE")
        self.assertEqual(quiet["coverage"]["code"], 1)


if __name__ == "__main__":
    unittest.main()
