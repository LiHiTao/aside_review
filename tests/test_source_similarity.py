import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.audit_ios_a_side import main
from scripts.code_lines import audit_code_lines
from scripts.source_similarity import GIT_OPTIONS, audit_source_similarity, git, target_branch


def program(prefix, count):
    return "".join(f"    let {prefix}{line} = appModel.resolveValue(at: {line})\n" for line in range(count))


class SourceSimilarityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="aside-similarity-test-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "target"
        self.root.mkdir()
        # Keep background Git maintenance from racing temporary fixture cleanup.
        git_options = patch("scripts.source_similarity.GIT_OPTIONS", (*GIT_OPTIONS, "-c", "maintenance.auto=false"))
        git_options.start()
        self.addCleanup(git_options.stop)
        (self.root / "Screen.swift").write_text(program("target", 50), encoding="utf-8")
        (self.root / "Pods").mkdir()
        (self.root / "Pods" / "SDK.swift").write_text(program("library", 100), encoding="utf-8")
        self.repo = self.base / "reference"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "master")
        git(self.repo, "config", "uploadpack.allowFilter", "true")
        git(self.repo, "config", "uploadpack.allowReachableSHA1InWant", "true")
        self.commit("README.md", "Default branch contains no app")
        git(self.repo, "checkout", "-qb", "Other/1.0")
        repositories = patch("scripts.source_similarity.REPOSITORIES", {"aside": self.repo.as_uri()})
        repositories.start()
        self.addCleanup(repositories.stop)

    def commit(self, filename, text):
        path = self.repo / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git(self.repo, "add", "-f", filename)
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.test",
            "commit", "-qm", filename)

    def check(self, policy=None):
        policy = policy or {}
        return audit_source_similarity(self.root, policy, audit_code_lines(self.root, policy),
                                       cache_dir=self.base / "cache")

    def reject_repository(self, name, stderr):
        def run(directory, *args, **kwargs):
            if directory.name == name and args[0] == "ls-remote":
                raise subprocess.CalledProcessError(128, args, stderr=stderr)
            return git(directory, *args, **kwargs)

        return patch("scripts.source_similarity.git", side_effect=run)

    def test_strict_boundary_and_refresh_use_branch_tip(self):
        (self.root / "Screen.swift").write_text(program("target", 50) + "// extra comment\n", encoding="utf-8")
        reference = program("target", 5).replace("    let ", "let   ").replace("\n", " // trailing\n")
        self.commit("Moved/Renamed.swift", reference + program("other", 20))
        self.commit("Vendor/SDK.swift", program("target", 50))
        self.commit("CustomSDK/SDK.swift", program("target", 50))
        policy = {"code_line_excluded_paths": ["CustomSDK"]}
        exact = self.check(policy)
        self.assertEqual(exact["status"], "PASS")
        self.assertIn("10.00%（5/50 行）", exact["actual"])
        self.assertIn("aside/Other/1.0", exact["actual"])
        self.assertIn("Moved/Renamed.swift:1", exact["evidence"][0]["excerpt"])
        self.commit("Moved/Renamed.swift", program("target", 6) + program("other", 20))
        over = self.check(policy)
        self.assertEqual(over["status"], "FAIL")
        self.assertIn("12.00%（6/50 行）", over["actual"])

    def test_uses_highest_branch_instead_of_combining_partial_matches(self):
        self.commit("Other.m", program("target", 5))
        git(self.repo, "checkout", "-qb", "Another", "master")
        self.commit("Other.mm", "".join(program("target", 10).splitlines(keepends=True)[5:]))
        self.assertEqual(self.check()["status"], "PASS")

    def test_unavailable_repository_is_inconclusive_unless_another_confirms_failure(self):
        self.commit("Feature.swift", program("target", 5))
        refs = {"aside": self.repo.as_uri(), "aside2": (self.base / "missing").as_uri()}
        with patch("scripts.source_similarity.REPOSITORIES", refs):
            self.assertEqual(self.check()["status"], "NOT_VERIFIABLE")
            self.commit("Feature.swift", program("target", 6))
            self.assertEqual(self.check()["status"], "FAIL")

    def test_permission_denied_uses_accessible_repositories_only(self):
        self.commit("Feature.swift", program("target", 5))
        repos = {"aside": self.repo.as_uri(), "aside2": self.repo.as_uri()}
        denied = b"remote: The project you were looking for could not be found or you don't have permission to view it."
        with patch("scripts.source_similarity.REPOSITORIES", repos):
            self.assertEqual(len(self.check()["details"]), 2)
            with self.reject_repository("aside2", denied):
                finding = self.check()
                self.assertEqual(finding["status"], "PASS")
                self.assertIn("比对范围：aside；", finding["actual"])
                self.assertIn("已跳过：aside2", finding["actual"])
                self.assertEqual([row["label"] for row in finding["details"]], ["aside/Other/1.0"])
                self.commit("Feature.swift", program("target", 6))
                self.assertEqual(self.check()["status"], "FAIL")

    def test_all_repositories_denied_is_inconclusive(self):
        denied = b"remote: You are not allowed to download code from this project."
        with self.reject_repository("aside", denied):
            finding = self.check()
        self.assertEqual(finding["status"], "NOT_VERIFIABLE")
        self.assertIn("已比较 0 个分支", finding["actual"])
        self.assertIn("已跳过：aside", finding["actual"])

    def test_ssh_auth_failure_does_not_treat_unknown_access_as_skipped(self):
        self.commit("Feature.swift", program("target", 5))
        repos = {"aside": self.repo.as_uri(), "aside2": self.repo.as_uri()}
        with patch("scripts.source_similarity.REPOSITORIES", repos):
            with self.reject_repository("aside2", b"git@gitlab.shutatech.com: Permission denied (publickey)."):
                finding = self.check()
        self.assertEqual(finding["status"], "NOT_VERIFIABLE")
        self.assertIn("读取失败：aside2", finding["actual"])

    def test_self_exclusion_uses_origin_ref(self):
        self.commit("Other.swift", program("other", 10))
        commit = git(self.repo, "rev-parse", "HEAD").decode().strip()
        git(self.root, "init", "-q", "-b", "Other/1.0")
        git(self.root, "remote", "add", "origin", "https://gitlab.shutatech.com/phx/ios/aside")
        git(self.root, "fetch", "-q", self.repo.as_uri(), "Other/1.0")
        git(self.root, "update-ref", "refs/heads/Other/1.0", commit)
        self.assertEqual(target_branch(self.root), ("aside", "Other/1.0", commit))
        self.commit("Other.swift", program("target", 50))
        git(self.repo, "checkout", "-qb", "Unrelated", "master")
        self.commit("Other.swift", program("other", 50))
        finding = self.check()
        self.assertEqual(finding["status"], "PASS")
        self.assertIn("跳过自身 1 个", finding["actual"])

    def test_cli_runs_gitlab_comparison_by_default_and_honors_override(self):
        self.commit("Feature.swift", program("target", 5))
        output = self.base / "report"
        args = [str(self.root), "--format", "json", "--output-dir", str(output)]

        def compare(root, policy, code_result):
            return audit_source_similarity(root, policy, code_result, cache_dir=self.base / "cache")

        with patch("scripts.audit_ios_a_side.ensure_latest", return_value=False), redirect_stdout(io.StringIO()):
            for flags, expected in (([], "PASS"), (["--compare-gitlab"], "PASS"),
                                    (["--no-compare-gitlab"], "NOT_VERIFIABLE")):
                with self.subTest(flags=flags), patch(
                    "scripts.audit_ios_a_side.audit_source_similarity", side_effect=compare,
                ) as similarity:
                    self.assertEqual(main(args + flags), 1)  # Other rules fail on the minimal fixture.
                    report = json.loads((output / "ios-aside-review.json").read_text(encoding="utf-8"))
                    finding = next(row for row in report["findings"] if row["id"] == "CODE-004")
                    self.assertEqual(finding["status"], expected)
                    if expected == "PASS":
                        similarity.assert_called_once()
                        self.assertIn("10.00%（5/50 行）", finding["actual"])
                    else:
                        similarity.assert_not_called()
                        self.assertIn("已关闭", finding["actual"])


if __name__ == "__main__":
    unittest.main()
