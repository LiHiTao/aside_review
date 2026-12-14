from pathlib import Path
import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from scripts.product_review.inventory import collect, text_file
from scripts.product_review.market import check_market, feedback
from scripts.product_review import analyze
from scripts.product_review.trust import check_trust


DESCRIPTION = "Track your family's orchard each season and organize a notebook of harvests."
BASE = 'Text("Record fruit weight")\nText("View orchard report")\nText("Compare harvests")\n'
CHECKOUT = """import StoreKit
func checkout() async {
    let state = try await product.purchase()
    wallet.credit(tokens)
}"""


class ProductReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.put("Main.swift", BASE)
        self.put("metadata/descriptions/en-US.txt", DESCRIPTION)
        self.put("App.xcodeproj/project.pbxproj", """buildSettings = {
PRODUCT_BUNDLE_IDENTIFIER = com.demo.farm;
}; name = Release;""")

    def put(self, name, data):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p

    def scan(self, code):
        self.put("Main.swift", BASE + code)
        return check_trust(collect(self.root))

    def test_apple_pay_and_iap_are_linked(self):
        self.put("Checkout.swift", CHECKOUT)
        result = self.scan('PrimaryButton(title: busy ? "Working" : "Authorize Apple Pay") {\nTask { await broker.checkout() }\n}')
        self.assertEqual(result['status'], 'WARN')
        self.assertEqual([(x["path"],x["line"]) for x in result["items"][0]["evidence"]],
                         [("Main.swift",4),("Main.swift",5),("Checkout.swift",3),("Checkout.swift",4)])

    def test_unrelated_next_button_is_not_its_handler(self):
        self.put("Checkout.swift", CHECKOUT)
        for snippet in ['Button("Apple Pay") { showPayment() }\nButton("Own credits") { checkout() }',
                        'Button("Apple Pay") { showPayment() }; Button("Own credits") { checkout() }',
                        'Button("Not Apple Pay") { checkout() }', 'Text("Apple Pay")\nfunc unrelated() { checkout() }']:
            with self.subTest(snippet=snippet):
                self.assertEqual(self.scan(snippet)["status"], "PASS")

    def test_encryption_needs_linked_direct_export(self):
        self.put("Data.swift", "func exportReport() { let raw = try JSONEncoder().encode(items); try raw.write(to: url) }")
        claim = 'Text("Export an encrypted archive")\nButton("Export") { model.exportReport() }'
        self.assertEqual(self.scan(claim)["status"], "WARN")
        self.assertEqual(self.scan('Text("Export an encrypted archive")')["status"], "PASS")
        self.put("Data.swift", "func exportReport() { let raw = try JSONEncoder().encode(items); let box = AES.GCM.seal(raw); box.write(to: url) }")
        self.assertEqual(self.scan(claim)["status"], "PASS")

    def test_toast_without_work(self):
        self.put("description.txt", "Compare current yield to the previous harvest.")
        source = """let button = PrimaryButton(title: "Compare harvest")
button.addTarget(self, action: #selector(doCompare), for: .touchUpInside)
@objc func doCompare() { Alerts.showSuccess(withStatus: "Compared") }"""
        self.assertEqual(self.scan(source)["status"], "WARN")
        self.assertEqual(self.scan(source.replace("Alerts.", "compute(); Alerts."))["status"], "PASS")
        self.assertEqual(self.scan(source.replace("button.addTarget", "other.addTarget"))["status"], "PASS")

    def test_reviews(self):
        self.assertEqual(self.scan('Text("Rate us to unlock credits • No ads")')["status"], "WARN")
        self.assertEqual(self.scan('Text("五星好评送积分")')["status"], "WARN")
        self.assertEqual(self.scan('Text("Rate us")\nText("Get free credits")')["status"], "PASS")
        self.assertEqual(self.scan('Text("We never reward 5-star reviews")')["status"], "PASS")

    def test_comments_and_literals_cannot_be_code(self):
        source = '''// Button("Give a 5-star review and earn tokens")
        /* if isReview { window.rootViewController = Swap() } */
        let notes = #"""
        if isReview { window.rootViewController = Swap() }
        Button("Give a 5-star review and earn tokens")
        """#
        let url = "https://example.test/rate"
        let web = WKWebView()
        web.load(request)'''
        self.assertEqual(self.scan(source)["status"], "PASS")

    def test_gate_requires_linked_sink(self):
        for source in ['if isReview { window.rootViewController = NewRoot() }',
                       'if reviewMode { present(controller, animated: true) }']:
            self.assertEqual(self.scan(source)["status"], "WARN")
        for source in ['if isReview { log() }; window.rootViewController = Main()',
                       'if isReviewingPhotos { banner.isHidden = true }',
                       'if isPreview { web.load(url) }']:
            self.assertEqual(self.scan(source)["status"], "PASS")

    def test_objc_and_headers(self):
        self.put("Flow.mm", "if (self.isReviewer) { [self presentViewController:page animated:YES completion:nil]; }")
        self.put("Label.m", '[button setTitle:@"Rate us to earn credits" forState:normal];')
        self.assertEqual(len(self.scan("")["items"]), 2)

    def test_offline_success_is_distinct_from_local_save(self):
        self.assertEqual(self.scan('guard isOnline else { queueOfflinePost(post); return .success(post) }')["status"], "WARN")
        self.assertEqual(self.scan('if isOffline { saveDraft(); return true }')["status"], "PASS")

    def test_debug_release_and_unknown(self):
        source = "#if DEBUG\nif isReview { window.rootViewController = NewRoot() }\n#endif"
        self.assertEqual(self.scan(source)["status"], "PASS")
        pbx = self.root/"App.xcodeproj/project.pbxproj"
        pbx.write_text('buildSettings = { SWIFT_ACTIVE_COMPILATION_CONDITIONS = "DEBUG"; }; name = Release;')
        self.assertEqual(self.scan(source)["status"], "WARN")
        pbx.unlink()
        self.assertEqual(self.scan(source)["status"], "NOT_VERIFIABLE")

    def test_unknown_has_no_clean_bill(self):
        self.put("Broken.m", b"\xff\x00\x02")
        self.put("Info.plist", b'<?xml version="1.0"?><plist><dict>')
        outcome = collect(self.root)
        self.assertEqual(len(outcome["issues"]), 2)
        self.assertEqual(check_trust(outcome)["status"], "NOT_VERIFIABLE")
        self.assertEqual(check_market(outcome)["status"], "NOT_VERIFIABLE")

    def test_project_exclusions(self):
        for name in ['Pods/SDK.swift', 'build/App.swift', 'AppTests/Test.swift', 'App.xcframework/Code.m',
                     'Third_Party/X.swift', 'legal/Example.swift', 'DerivedData/Output.swift']:
            self.put(name, 'if reviewMode { present(view) }')
        self.put('App/Assets.xcassets/AppIcon.appiconset/main.png', b'1'*5000)
        self.put('App/Assets.xcassets/Orchard.imageset/fruit.png', b'2'*5000)
        (self.root/"link.swift").symlink_to(self.root/"Pods/SDK.swift")
        result = collect(self.root)
        self.assertEqual(len(result["code"]),1)
        self.assertEqual(len(result["assets"]),1)
        self.assertEqual(check_trust(result)["status"], "PASS")

    def test_custom_exclusions_apply_to_exact_names_and_relative_paths(self):
        for name in ("App/ExternalSDK/Model.swift", "App/Secret/Model.swift", "App/Skip.swift",
                     "App/Status.swift", "Other/Skip.swift", "Other/Secret/Model.swift"):
            self.put(name, "if reviewMode { present(view) }")
        self.put("App/Resources/Preview.png", b"0" * 5000)
        result = collect(self.root, ignored=("ExternalSDK", "./App/Secret/", "Skip.swift",
                                             "App/Status.swift", "App/Resources/Preview.png",
                                             "metadata/descriptions/en-US.txt"))
        self.assertEqual(set(result["code"]), {"Main.swift", "Other/Secret/Model.swift"})
        self.assertEqual(result["assets"], {})
        self.assertEqual(result["descriptions"], [])
        self.assertEqual(result["issues"], [])

    def test_text_input_rejects_special_files_and_symlinks(self):
        alias = self.root / "alias.txt"
        alias.symlink_to(self.root / "Main.swift")
        pipe = self.root / "pipe.txt"
        os.mkfifo(pipe)
        for path in (self.root, alias, pipe):
            with self.subTest(path=path), patch.object(Path, "open", side_effect=AssertionError("read")):
                with self.assertRaisesRegex(ValueError, "常规文本文件"):
                    text_file(path)

    def test_text_inputs_are_bounded_and_detect_utf16(self):
        self.assertEqual(text_file(self.put("feedback.txt", "截图".encode("utf-16"))), "截图")
        for raw in (b"\x00xyz", b"a" * (4 * 1024 * 1024 + 1)):
            with self.assertRaises(ValueError):
                text_file(self.put("feedback.txt", raw))

    def test_release_bundle(self):
        path = self.root / "App.xcodeproj/project.pbxproj"
        path.write_text(path.read_text() + "\nbuildSettings = {\nPRODUCT_BUNDLE_IDENTIFIER = demo.test;\n}; name = Debug;")
        self.assertEqual(collect(self.root)["bundle"], "com.demo.farm")
        path.write_text(path.read_text().replace("name = Debug", "name = Release"))
        self.assertEqual(collect(self.root)["bundle"], "")

    def test_market_corroborates_listing(self):
        self.put("description.txt", "Set up your wallpaper archive and revisit your lock screen designs.")
        self.assertEqual(check_market(collect(self.root))["status"], "NOT_VERIFIABLE")
        self.put("Main.swift", BASE+'Text("Choose a wallpaper")')
        result = check_market(collect(self.root))
        self.assertEqual(result["status"], "WARN")
        self.assertEqual(len(result["items"][0]["evidence"]), 2)

    def test_market_does_not_use_accidental_mentions(self):
        self.put("description.txt", "Not a dating app. Track an orchard from bud to harvest.")
        self.put("PrivacyPolicy.html", "dating app, fortune telling, wallpapers")
        self.put("Main.swift", BASE+'Text("No dating allowed")\nlet foo = "wallpaper"')
        result = check_market(collect(self.root))
        self.assertEqual(result["items"], [])
        self.assertEqual(result["status"], "NOT_VERIFIABLE")

    def test_task_evidence_independent_of_category_keywords(self):
        self.put("description.txt", "Scan a barcode, compare current weights and export a detailed report.")
        self.put("Main.swift", BASE+'Text("Scan a barcode")\nText("Export to PDF")')
        result = check_market(collect(self.root), [("Peer.txt", "Scan, analyze and export a report.")])
        self.assertEqual(result["status"], "WARN")
        self.assertIn("导出", result["items"][0]["shared"][-1])
        self.assertEqual(check_market(collect(self.root), [("Peer.txt","Brief")])["status"], "NOT_VERIFIABLE")

    def test_metadata_limits_and_no_credentials(self):
        (self.root/"metadata/descriptions/en-US.txt").unlink()
        self.put("app_store_config.json", json.dumps({"app_info_localizations":[{"subtitle":"Notebook"}],
            "version":{"localizations":[{"description": DESCRIPTION}],"app_review":{"password":"secret"}},
            "iap_products":[{"description":"Dating app"}]}))
        data = collect(self.root)
        self.assertEqual(data["descriptions"][0][2], DESCRIPTION)
        self.assertEqual(data["headlines"][0][2], "Notebook")
        self.assertNotIn("secret", str(data))

    def test_history_never_assigns_subclause_and_no_review_text(self):
        notes = "4.3 被拒\n4.3a被拒\n4.3（b）截图\n5.6.3\n4.30\n5.60\n2.5.19"
        self.assertEqual([x["label"] for x in feedback(notes)],
                         ["4.3","4.3(a)","4.3(b)","5.6.3","2.5.19","截图需人工核对"])
        report = analyze(collect(self.root), notes="4.3 拒审 reviewer-private-data")
        self.assertEqual([topic["label"] for topic in report["history"]], ["4.3"])
        self.assertIn("不推定", report["history"][0]["action"])
        self.assertNotIn("reviewer-private-data", json.dumps(report, ensure_ascii=False))
        self.assertEqual(report["findings"]["4.3(a)"]["status"],"NOT_VERIFIABLE")

    def test_empty_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            report = analyze(collect(folder))
        self.assertEqual({s["status"] for s in report["findings"].values()}, {"NOT_VERIFIABLE"})

    def test_extra_generic_function_does_not_override_shared_tasks(self):
        self.put("description.txt", "Scan a barcode, compare weights, set a reminder and export a detailed report.")
        self.put("Main.swift", BASE+'Text("Scan a barcode")\nText("Export to PDF")\nText("Reminder")')
        item = check_market(collect(self.root), [("Peer.txt", "Scan, analyze and export a report.")])["items"][0]
        self.assertEqual(item["status"], "WARN")
        self.assertEqual(item["additional"], ["定时提醒"])

    def test_claims_and_interface_must_be_related(self):
        self.put("description.txt", "Scan a barcode, use a voice note, and set a reminder for tomorrow.")
        self.put("Main.swift", BASE+'Text("Export to PDF")\nText("Filter by year")')
        self.assertEqual(check_market(collect(self.root), [("ref","Scan, compare and export.")])["status"], "NOT_VERIFIABLE")

    def test_end_to_end_read_only(self):
        def snapshot():
            return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob("*") if p.is_file()}
        before = snapshot()
        with patch("socket.socket", side_effect=AssertionError("network")):
            result = analyze(collect(self.root))
        serialised = json.dumps(result, ensure_ascii=False)
        self.assertEqual(result, json.loads(serialised))
        self.assertEqual(snapshot(), before)
        self.assertEqual(result["id"], "REVIEW-002")
        self.assertEqual(list(result["findings"]), ["5.6", "4.3(a)", "4.3(b)"])
        self.assertNotIn(str(self.root), serialised)
        self.assertNotIn("ios-aside-review", serialised)


if __name__ == "__main__":
    unittest.main()
