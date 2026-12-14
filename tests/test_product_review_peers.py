import json
import unittest

from scripts.product_review.peers import compare


def project(name, *, words="Garden", assets="plant"):
    labels = ("Dry roots", "Autumn bloom", "New seed tray", "Winter storage",
              "Harvest planner", "Mark mature", "Collect seeds", "Plant notes")
    return {
        "name": name, "bundle": f"test.local.{name}", "issues": [],
        "ui": [(f"{name}.swift", i + 2, words + " " + text) for i, text in enumerate(labels)],
        "assets": {f"{name}/Image{i}.png": f"{assets}{i}" for i in range(5)},
        "descriptions": [], "code": {},
    }


class Peers(unittest.TestCase):
    def test_shared_lab_signing_id_does_not_identify_one_product(self):
        a, b = project("First"), project("Second")
        a["bundle"] = b["bundle"] = "com.lhtdev.test"
        pair = compare(a, [b])["comparisons"][0]
        self.assertEqual(pair["status"], "NOT_VERIFIABLE")
        self.assertEqual(pair["signals"], ["ui", "assets"])

    def test_no_control_or_only_same_app(self):
        a, b = project("First"), project("Second")
        b["bundle"] = a["bundle"].upper()
        self.assertEqual(compare(a, [])["status"], "NOT_VERIFIABLE")
        same = compare(a, [b])
        self.assertEqual(same["status"], "NOT_VERIFIABLE")
        self.assertEqual(same["comparisons"][0]["status"], "SKIPPED")
        self.assertEqual(compare(a, [b, project("Other", assets="dish", words="Dining")])["status"], "PASS")

    def test_unknown_identity_and_partial_are_not_confirmed(self):
        a, b = project("First"), project("Second")
        for bundle in ("", None, "$(APP_ID)"):
            b["bundle"] = bundle
            review = compare(a, [b])
            self.assertEqual(review["status"], "NOT_VERIFIABLE")
            self.assertEqual(review["comparisons"][0]["identity"], "unknown")
            self.assertEqual(review["comparisons"][0]["signals"], ["ui", "assets"])
        a["issues"] = ["source unreadable"]
        self.assertEqual(compare(a, [project("Third")])["status"], "NOT_VERIFIABLE")

    def test_two_independent_matches_have_paths_for_each_app(self):
        result = compare(project("First"), [project("Second")])
        self.assertEqual(result["status"], "WARN")
        self.assertEqual(result["comparisons"][0]["metrics"]["ui"]["shared"], 8)
        rows = result["items"][0]["evidence"]
        self.assertEqual({e["path"] for e in rows},
                         {"First.swift", "Second.swift", "First/Image0.png", "Second/Image0.png"})
        self.assertIn("Second", rows[1]["text"])
        self.assertEqual(rows[1]["line"], 2)
        json.dumps(result)

    def test_never_pool_signals_from_different_apps(self):
        a, b, c = project("A"), project("B", assets="sand"), project("C", words="Seaside")
        result = compare(a, [b, c])
        self.assertEqual([p["signals"] for p in result["comparisons"]], [["ui"], ["assets"]])
        self.assertEqual(result["status"], "PASS")

    def test_boilerplate_and_repeated_assets_do_not_inflate_counts(self):
        a, b = project("A"), project("B")
        for app in (a, b):
            app["ui"] = [("About.swift", 3, word) for word in (
                "Get started", "Privacy Policy", "Terms of Service", "Choose Photo", "Delete Account",
                "Restore Purchases", "Sign in", "用户协议", "隐私政策", "保存更改", "Try again", "Go")]
            app["assets"] = {f"AppIcon.appiconset/Image{i}.png": str(i) for i in range(8)}
            app["assets"].update({f"dup{i}.jpg": "same" for i in range(12)})
        result = compare(a, [b])
        self.assertEqual(result["status"], "NOT_VERIFIABLE")
        metrics = result["comparisons"][0]["metrics"]
        self.assertEqual(metrics["ui"]["target"], 0)
        self.assertEqual(metrics["assets"]["shared"], 1)

    def test_high_code_reuse_alone_does_not_warn_and_renaming_does_not_hide_it(self):
        a, b = project("A"), project("B", assets="holiday", words="Travel")
        # Distinct line structures with punctuation and control flow. No identifier is evidence.
        raw = "\n".join("if result != nil { return result.add(" + ", ".join(["value"] * n) + ") }"
                        for n in range(1, 15))
        raw += "\n" + raw.replace("if result != nil", "guard let result = result else")
        a["code"]["Flow.swift"] = raw
        b["code"]["New.swift"] = raw.replace("result", "input").replace("value", "sample")
        result = compare(a, [b])
        self.assertEqual(result["comparisons"][0]["signals"], ["code"])
        self.assertEqual(result["status"], "PASS")
        b["ui"] = a["ui"]
        result = compare(a, [b])
        self.assertEqual(result["status"], "WARN")
        self.assertNotIn("result.add", json.dumps(result))

    def test_description_cjk_and_latin(self):
        for text in ("Design and grow your own garden over time by collecting detailed seasonal "
                     "notes about each bloom in a shared notebook for the whole family.",
                     "记录每一株植物的开花时间和浇水情况，按照季节整理成长照片与家庭观察日记。"):
            a, b = project("A"), project("B", assets="other")
            for app in (a, b):
                app["descriptions"] = [("description.txt", 8, "Privacy Policy\n" + text)]
            result = compare(a, [b])
            self.assertEqual(result["comparisons"][0]["signals"], ["ui", "descriptions"])
            self.assertEqual(result["status"], "WARN")
            self.assertEqual(result["items"][0]["evidence"][-1]["line"], 9)

    def test_coverage_uses_larger_denominator_and_includes_boundary(self):
        a, b = project("A"), project("B")
        b["assets"].update({"B/Image3.png": "new", "B/Image4.png": "another"})
        self.assertEqual(compare(a, [b])["status"], "WARN")  # 3 shared of 5
        b["assets"]["B/more.png"] = "added"
        result = compare(a, [b])
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["comparisons"][0]["metrics"]["assets"]["coverage"], 0.5)


if __name__ == "__main__":
    unittest.main()
