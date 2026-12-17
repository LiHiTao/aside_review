"""Offline examples for CRASH-001. The snippets are read as text, never run."""
from pathlib import Path
import tempfile
import unittest

from scripts.crash_risks import audit_crash_risks


ALERT = '''func confirmExit() {
    let alert = UIAlertController(title: "Confirm", message: nil, preferredStyle: .alert)
    alert.addAction(UIAlertAction(title: "Cancel", style: .cancel, handler: nil))
    alert.addAction(UIAlertAction(title: "Exit", style: .destructive, handler: { _ in
        exit(0)
    }))
    present(alert, animated: true)
}'''


class CrashRiskTests(unittest.TestCase):
    def scan(self, source=None, *, path="App/Screen.swift", extra=None, policy=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            files = dict(extra or {})
            if source is not None:
                files[path] = source
            for name, data in files.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data if isinstance(data, bytes) else data.encode())

            def snapshot():
                return {p.relative_to(root): p.read_bytes() if p.is_file() else None
                        for p in root.rglob("*")}

            before = snapshot()
            finding = audit_crash_risks(root, policy or {})
            self.assertEqual(before, snapshot())
            self.assertEqual(finding["id"], "CRASH-001")
            self.assertTrue(finding["actual"])
            self.assertNotIn(str(root), str(finding))
            return finding

    def test_exit_in_destructive_alert_has_source_location(self):
        finding = self.scan(ALERT)
        self.assertEqual(finding["status"], "FAIL")
        self.assertTrue(finding["manual_check"])
        self.assertTrue(finding["details"])
        point = next(e for e in finding["evidence"] if "exit" in e["excerpt"])
        self.assertEqual((point["path"], point["line"]), ("App/Screen.swift", 5))
        self.assertEqual(self.scan(ALERT.replace("exit(0)", "dismiss(animated: true)"))["status"], "PASS")

    def test_process_termination_across_languages(self):
        for path, snippet in [
            ("Screen.swift", "import Darwin\nfunc quit() { Darwin.exit(1) }"),
            ("Screen.swift", "func quit() { kill(getpid(), SIGKILL) }"),
            ("Screen.m", "@implementation Screen\n- (void)close { exit(0); }\n@end"),
            ("Screen.mm", "void closeApp() { abort(); }"),
            ("Native.c", "void quit(void) { _exit(1); }"),
            ("Native.cpp", "void quit() { exit(EXIT_FAILURE); }"),
        ]:
            with self.subTest(path=path, snippet=snippet):
                self.assertEqual(self.scan(snippet, path=path)["status"], "FAIL")

    def test_potential_swift_traps_are_warnings(self):
        for expression in [
            'fatalError("missing record")', "let rows = try! database.fetch()",
            "let item = value as! Record", "let title = selection!.title",
        ]:
            with self.subTest(expression=expression):
                result = self.scan("func present() { " + expression + " }")
                self.assertEqual(result["status"], "WARN")
                self.assertTrue(result["evidence"])
                self.assertTrue(result["manual_check"])

    def test_comments_and_prose_are_not_calls(self):
        source = '''// exit(0)
        /* abort(); /* exit(1) */ */
        let message = "fatalError() try! as! exit(0)"
        let sample = #"""
        Darwin.exit(1)
        let name = user!.name
        """#
        '''
        self.assertEqual(self.scan(source)["status"], "PASS")
        self.assertEqual(self.scan('NSString *s = @"exit(0)"; // abort()', path="Copy.m")["status"], "PASS")

    def test_declarations_members_and_nontrapping_operators(self):
        source = '''struct Router {
            func exit(_ id: Int) { }
            func close() { self.exit(0) }
        }
        if !ready || result != nil { router.exit(0) }
        let row = try? source.fetch()
        let item = row as? Record
        let title = item?.name
        '''
        self.assertEqual(self.scan(source)["status"], "PASS")
        self.assertEqual(self.scan("extern void exit(int);\nvoid keep(void) {}", path="File.c")["status"], "PASS")

    def test_external_test_and_ignored_code(self):
        extra = {f"{folder}/Exit.swift": ALERT for folder in ("Pods", "Tests", "AppUITests", "Imported")}
        self.assertEqual(self.scan("let live = true", extra=extra,
                                   policy={"ignored_paths": ["Imported"]})["status"], "PASS")

    def test_release_controls_debug_only_calls(self):
        source = "func show() {\n#if DEBUG\nexit(0)\n#else\nshowHome()\n#endif\n}"
        for flag, expected in [("", "PASS"), ("DEBUG", "FAIL"), ("$(inherited)", "NOT_VERIFIABLE")]:
            with self.subTest(flag=flag):
                settings = ('x = { isa = XCBuildConfiguration; buildSettings = { '
                            f'SWIFT_ACTIVE_COMPILATION_CONDITIONS = "{flag}"; '
                            '}; name = Release; };')
                extra = {"App.xcodeproj/project.pbxproj": settings}
                self.assertEqual(self.scan(source, extra=extra)["status"], expected)

    def test_unknown_build_conditions_require_review(self):
        source = "func show() {\n#if CUSTOM_FLAG\nexit(0)\n#endif\n}"
        self.assertEqual(self.scan(source)["status"], "NOT_VERIFIABLE")

    def test_incomplete_input_does_not_pass(self):
        for source in (None, "", b"\xff\x81", "/* unclosed"):
            with self.subTest(source=source):
                self.assertEqual(self.scan(source)["status"], "NOT_VERIFIABLE")
        self.assertEqual(self.scan("let live = true", extra={"Bad.m": b"\xff"})["status"], "NOT_VERIFIABLE")

    def test_known_termination_takes_precedence_over_warn_and_unreadable(self):
        finding = self.scan(ALERT, extra={"A.swift": "let user = try! load()", "B.m": b"\xff"})
        self.assertEqual(finding["status"], "FAIL")
        self.assertIn("App/Screen.swift", [e["path"] for e in finding["evidence"]])

    def test_local_names_and_signatures_do_not_mask_other_calls(self):
        for source in (
            "func onTap(exit: (Int) -> Void) { exit(0) }",
            "let done = alert { exit in exit(0) }",
            "enum Route { case save, exit(Int) }",
            "func close() { exit() }",
            "func close() { exit(code: .done) }",
            "func close() { abort(operation) }",
            "struct Router { func exit(_ id: Int) {} ; func close() { exit(0) } }",
            "let exit = cancel; exit(1)",
        ):
            with self.subTest(source=source):
                self.assertEqual(self.scan(source)["status"], "PASS")
        for source in (
            "func exit() {}; func close() { exit(0) }",
            "let exit = cancel; Darwin.exit(1)",
            "struct Router { func exit(_ id: Int) {} }; func quit() { exit(0) }",
            "switch action { case .quit: exit(0); default: break }",
        ):
            with self.subTest(source=source):
                self.assertEqual(self.scan(source)["status"], "FAIL")

    def test_c_family_and_signal_boundaries(self):
        for snippet in ["std::exit(1);", "::abort();", "quick_exit(1);", "_Exit(2);",
                        "__builtin_trap();", "raise(SIGABRT);", "kill(getpid(), SIGTERM);"]:
            self.assertEqual(self.scan(snippet, path="App/main.cpp")["status"], "FAIL", snippet)
        for snippet in ['R"doc( exit(0); " )doc";', "kill(pid, SIGTERM);", "raise(SIGUSR1);",
                        "client->exit(0);", "flow::exit(0);", "kill(getpid(), 0);"]:
            self.assertEqual(self.scan(snippet, path="App/main.mm")["status"], "PASS", snippet)
        for snippet in ['@throw exception;', '[NSException raise:@"Bad" format:@"invalid"];']:
            self.assertEqual(self.scan(snippet, path="App/View.m")["status"], "WARN")
        self.assertEqual(self.scan("#define QUIT() exit(0)",path="App/main.h")["status"], "NOT_VERIFIABLE")

    def test_regex_and_interpolation(self):
        for snippet in ['let name = #/exit(0)/#', 'let r = /abort()/']:
            self.assertEqual(self.scan(snippet)["status"], "PASS")
        result = self.scan(r'let message = "private-string \(Darwin.exit(0))"')
        self.assertEqual(result["status"], "FAIL")
        self.assertNotIn("private-string", str(result["evidence"]))

    def test_force_operators_exclude_declarations_and_safe_literals(self):
        for snippet in ['@IBOutlet weak var field: UILabel!', 'var box: [String]!', 'func name() -> String! {}',
                        'let value = URL(string: "https://example.com/legal")!',
                        'let offer = Decimal(string: "14.99")!', 'let value = data != nil && data!.isEmpty']:
            self.assertEqual(self.scan(snippet)["status"], "PASS", snippet)
        for snippet in ['let photo = UIImage(named: "photo")!', 'let url = URL(string: input)!',
                        'let n = Decimal(string: "bad")!', 'let x = dict[key]!', 'let x = a.first!',
                        'precondition(false, "failed")', 'preconditionFailure("error")']:
            self.assertEqual(self.scan(snippet)["status"], "WARN", snippet)

    def test_debug_flag_language_and_definition(self):
        settings = ('b = { buildSettings = { GCC_PREPROCESSOR_DEFINITIONS = "DEBUG=0"; '
                    'OTHER_SWIFT_FLAGS = "-DDEBUG"; }; name = Release; };')
        extra = {"App.xcodeproj/project.pbxproj": settings}
        for condition, language, status in [("if DEBUG","swift","FAIL"), ("if DEBUG","m","PASS"),
                                             ("ifdef DEBUG","m","FAIL"), ("if !DEBUG","m","FAIL"),
                                             ("if defined(DEBUG)","m","FAIL"), ("if !defined(DEBUG)","m","PASS")]:
            with self.subTest(condition=condition, language=language):
                src = "#" + condition + "\nexit(0)\n#endif"
                self.assertEqual(self.scan(src,path="Main."+language,extra=extra)["status"], status)

    def test_policy_scope_and_incomplete_file(self):
        result = self.scan(ALERT, extra={"Main/Scene.swift":"func show() {}"},
                           policy={"a_side_source_paths":["Main"]})
        self.assertEqual(result["status"], "PASS")
        result = self.scan(ALERT, extra={"App/Live.swift":"let n = 2"},
                           policy={"code_line_excluded_paths":["App/Screen.swift"]})
        self.assertEqual(result["status"], "PASS")
        result = self.scan("func main() {}", extra={"Other.m":b"\xff"})
        self.assertIn("Other.m",result["actual"])

    def test_checklist_reports_screenshot_case_without_running_the_app(self):
        from scripts.audit_ios_a_side import Auditor, RULE_ORDER, markdown_report

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            screen = root / "Alert.swift"
            screen.write_text(ALERT)
            auditor = Auditor(root).run()
            report = auditor.report()
            self.assertEqual(report["schema_version"], "2.0")
            self.assertEqual(len(RULE_ORDER), 24)
            self.assertEqual(RULE_ORDER[RULE_ORDER.index("CODE-004")+1], "CRASH-001")
            self.assertEqual(tuple(f["id"] for f in report["findings"]), RULE_ORDER)
            row = next(f for f in report["findings"] if f["id"] == "CRASH-001")
            self.assertEqual(row["status"], "FAIL")
            self.assertIn("exit(0)", row["actual"])
            self.assertIn("Alert.swift:5", markdown_report(report))
            self.assertIn("CRASH-001", markdown_report(auditor.report(only_failures=True)))
            self.assertEqual(screen.read_text(), ALERT)
            screen.write_text(ALERT.replace("exit(0)", "dismiss(animated: true)"))
            fixed = Auditor(root).run()
            self.assertEqual(next(f["status"] for f in fixed.report()["findings"] if f["id"] == "CRASH-001"), "PASS")
            self.assertNotIn("CRASH-001", markdown_report(fixed.report(only_failures=True)))

    def test_multiline_qualified_call_and_multiple_results(self):
        src = 'let photo = picture!\nDarwin\n    .exit /* comment */ (\n    0\n)\n'
        result = self.scan(src)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual([d["status"] for d in result["details"]], ["FAIL", "WARN"])
        self.assertEqual(result["evidence"][0]["line"], 3)
        self.assertIn("exit(0)", result["actual"])
