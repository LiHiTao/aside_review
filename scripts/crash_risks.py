"""CRASH-001: local source indicators, not reachability or a runtime crash log."""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from pathlib import Path
import re

if __package__:
    from .code_lines import EXCLUDED_DIRS, LexicalError, audit_code_lines, mask_source_comments
    from .product_review.inventory import RELEASE, branches
else:
    from code_lines import EXCLUDED_DIRS, LexicalError, audit_code_lines, mask_source_comments
    from product_review.inventory import RELEASE, branches


RANK = {"PASS": 0, "NOT_VERIFIABLE": 1, "WARN": 2, "FAIL": 3}
TERMINATE = {"exit", "_exit", "_Exit", "quick_exit", "abort", "__builtin_trap"}
TRAPS = {"fatalError", "preconditionFailure", "precondition"}
NAMES = "|".join(sorted(TERMINATE | TRAPS | {"kill", "raise"}))
CALL = re.compile(rf"\b(?P<name>{NAMES})\s*\(")
SIGNAL = r"(?:SIGKILL|SIGABRT|SIGTERM|SIGILL|SIGSEGV|SIGTRAP|SIGBUS)"
SELF_KILL = re.compile(rf"\s*(?:Darwin\s*\.\s*)?getpid\s*\(\s*\)\s*,\s*(?:Darwin\s*\.\s*)?{SIGNAL}\s*\)")
RAISE = re.compile(rf"\s*(?:Darwin\s*\.\s*)?{SIGNAL}\s*\)")
MEMBER = re.compile(r"(?:([\w$]+)\s*)?(\.|->|::)\s*$")
DECL = re.compile(rf"\b(?:func|var|let|case)\s+({NAMES})\b")
C_DECL = re.compile(r"\b(?:void|int|long|bool|auto|pid_t|__attribute__\s*\(\(\w+\)\))\s*$")
OBJC_THROW = re.compile(r"@throw\b|\[\s*NSException\s+raise\s*:")
FORCE = re.compile(r"\b(?:try|as)!(?!=)|(?:\b[\w$]+|[)\]])!(?!=)")
TYPE_SUFFIX = re.compile(r"(?:\b(?:let|var)\s+\w+\s*:|->|\btypealias\s+\w+\s*=)\s*[^={};\n]*$")
MACRO = re.compile(r"(?m)^[ \t]*#[ \t]*define\b(?:[^\n]*\\\n)*[^\n]*")
EXIT_ADVICE = "移除直接终止进程的调用。退出当前页面可用 dismiss 或返回导航上一级，异常时提供重试或安全返回。"
TRAP_ADVICE = "核对触发条件和失败分支。用可恢复的错误处理替代强制中断，必要时复核已符号化的崩溃日志。"
UNKNOWN_ADVICE = "核对 Release 编译条件、目标成员和源码完整性后复测。"


def _configs(root, all_texts):
    if all_texts is not None:
        return [raw for path, raw in all_texts.items() if path.name == "project.pbxproj"
                and not any(part.lower() in EXCLUDED_DIRS for part in path.relative_to(root).parts)]
    return [p.read_text(encoding="utf-8-sig") for p in root.rglob("project.pbxproj")
            if not p.is_symlink() and p.is_file()
            and not any(part.lower() in EXCLUDED_DIRS for part in p.relative_to(root).parts)]


def _release_conditions(configs, swift):
    """C's DEBUG=0 is defined but false. Swift uses its own -D conditions."""
    states = set()
    settings = (r"SWIFT_ACTIVE_COMPILATION_CONDITIONS|OTHER_SWIFT_FLAGS" if swift else
                r"GCC_PREPROCESSOR_DEFINITIONS|OTHER_CFLAGS|OTHER_CPLUSPLUSFLAGS")
    for config in configs:
        for match in RELEASE.finditer(config):
            values = re.findall(rf'\b(?:{settings})\s*=\s*([^;]*);', match[1])
            fields = " ".join(values)
            header = config[config.rfind("{", 0, match.start()):match.start()]
            flags = re.findall(r'(?<!\w)(?:-D\s*)?DEBUG\b(?:\s*=\s*([^\s,")]+))?', fields)
            if ("baseConfigurationReference" in header or "$(" in fields or
                    re.search(rf'\b(?:{settings})\[', match[1]) or "-UDEBUG" in fields):
                return None, None
            if not flags:
                states.add((False, False))
            for flag in flags:
                if flag not in ("", "0", "1") or (swift and flag):
                    return None, None
                states.add((flag != "0", True))
    return states.pop() if len(states) == 1 else (None, None)


def _prepare(code, swift, conditions):
    debug, defined = conditions
    if swift:
        # Regex literals can contain code-shaped text. Keep offsets and line numbers.
        code = re.sub(r"(#+)/.*?/\1", lambda m: re.sub(r"[^\n]", " ", m[0]), code, flags=re.S)
        code = re.sub(r"(?m)(?P<lead>(?:[=(:,]|\breturn)[ \t]*)/(?:\\.|[^/\\\n])+/",
                      lambda m: m["lead"]+" "*(len(m[0])-len(m["lead"])), code)
    elif defined is not None:
        def replace(m):
            invert = m[1] == "ifndef" or bool(m[2])
            return ("#if " + str(int(defined != invert))).ljust(len(m[0]))
        code = re.sub(r"(?m)^[ \t]*#[ \t]*(?:(ifdef|ifndef)[ \t]+DEBUG|if[ \t]+(!?)[ \t]*"
                      r"defined[ \t]*(?:\([ \t]*DEBUG[ \t]*\)|DEBUG))[ \t]*$", replace, code)
    return branches(code, debug)


def _local_bindings(code):
    """Collect Swift bindings by enclosing brace so unrelated types cannot mask a real call."""
    scopes = [set()]
    by_brace = {-1: scopes[0]}
    for m in re.finditer(DECL.pattern + r"|[{}]", code):
        if m[0] == "{":
            scope = set()
            before = code[max(0, m.start()-512):m.start()]
            header = re.search(r"\b(?:func\s+\w+|init)\s*\(([^{};]*)\)[^{};]*$", before)
            if header:
                scope.update(re.findall(rf"\b({NAMES})\s*:", header[1]))
            closure = re.match(r"\s*([^{};\n]{1,180}?)\s+in\b", code[m.end():m.end()+200])
            if closure:
                scope.update(re.findall(rf"\b({NAMES})\b", closure[1]))
            scopes.append(scope)
            by_brace[m.start()] = scope
        elif m[0] == "}":
            if len(scopes) > 1:
                scopes.pop()
        else:
            if (m[0].startswith("func") and m[1] in {"exit", "_exit", "_Exit", "quick_exit"}
                    and re.match(r"\s*\(\s*\)", code[m.end():m.end()+30])):
                continue
            scopes[-1].add(m[1])
    return by_brace


def _calls(code, swift):
    if not CALL.search(code):
        return
    bindings = _local_bindings(code) if swift else {}
    scopes = [bindings.get(-1, set())]
    braces = iter(re.finditer(r"[{}]", code)) if bindings else iter(())
    brace = next(braces, None)
    for match in CALL.finditer(code):
        start, name = match.start(), match["name"]
        while brace and brace.start() < start:
            if brace[0] == "{":
                scopes.append(bindings[brace.start()])
            elif len(scopes) > 1:
                scopes.pop()
            brace = next(braces, None)
        prefix = code[max(0, start-120):start]
        qualifier = MEMBER.search(prefix)
        if qualifier:
            namespace, operator = qualifier.groups()
            if operator == "::":
                if swift or namespace not in (None, "std"):
                    continue
            elif operator != "." or not swift or namespace != ("Swift" if name in TRAPS else "Darwin"):
                continue
        elif swift:
            if any(name in scope for scope in scopes) or re.search(r"\b(?:func\s*|case\b[^{;:\n]*)$", prefix):
                continue
        elif C_DECL.search(prefix):
            continue
        args = code[match.end():match.end()+180]
        if name in {"exit", "_exit", "_Exit", "quick_exit"} and re.match(r"\s*(?:\)|\w+\s*:(?!:))", args):
            continue  # A zero-argument or labelled call is a different API.
        if name in {"abort", "__builtin_trap"} and not re.match(r"\s*\)", args):
            continue
        if name == "kill" and not SELF_KILL.match(args):
            continue
        if name == "raise" and not RAISE.match(args):
            continue
        if name in TRAPS:
            if not swift or (name == "precondition" and not re.match(r"\s*false\s*[,)]", args)):
                continue
            yield start, "WARN", name, "显式运行时中断", TRAP_ADVICE
        else:
            short = re.match(r"\s*([+-]?\d+|EXIT_SUCCESS|EXIT_FAILURE)?\s*\)", args)
            label = name + "(" + ((short[1] or "") if short else "…") + ")"
            yield start, "FAIL", label, "主动终止进程", EXIT_ADVICE


# Narrow, conventional literal forms. Unvalidated and interpolated arguments still warn.
PLAIN_LITERAL = re.compile(
    r'\b(?:URL\s*\(\s*string:\s*"https?://[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)+(?:/[A-Za-z0-9_./~-]*)?"'
    r'|Decimal\s*\(\s*string:\s*"-?\d{1,16}(?:\.\d{1,8})?")\s*\)$')


def _risks(code, suffix, raw):
    swift = suffix == ".swift"
    yield from _calls(code, swift)
    if swift:
        for match in FORCE.finditer(code):
            value = match[0]
            if value in ("as!", "try!"):
                label = "强制类型转换" if value == "as!" else "强制执行可能抛错的调用"
                yield match.start(), "WARN", value, label, "用 as? 或 do/catch 处理类型不符、读取失败等场景。"
                continue
            prefix = code[max(0, match.start()-180):match.start()].split("\n")[-1]
            if value == ")!" and PLAIN_LITERAL.search(raw[max(0, match.start()-512):match.end()-1]):
                continue
            if TYPE_SUFFIX.search(prefix) or (value[0].isupper() and prefix.rstrip().endswith(":")):
                continue
            if value[0].isalpha() and re.search(rf"\b{re.escape(value[:-1])}\s*(?:==\s*nil\s*\|\||!=\s*nil\s*&&)[^;&|]*$", prefix):
                continue
            yield match.start(), "WARN", "强制解包", "可选值可能为空", "确认可选值来源，使用 guard let、if let 或合理的缺省处理。"
    elif suffix in (".m", ".mm", ".h"):
        for match in OBJC_THROW.finditer(code):
            yield match.start(), "WARN", match[0].strip(), "显式抛出异常", "复核异常能否被捕获，优先处理可恢复的错误。"


def audit_crash_risks(root: Path, policy, *, code_result=None, sources=None, all_texts=None):
    root = root.resolve()
    if code_result is None:
        code_result = audit_code_lines(root, policy)
    details = []
    scanned = 0
    incomplete = code_result["status"] == "NOT_VERIFIABLE"
    try:
        configs = _configs(root, all_texts)
    except (OSError, UnicodeError):
        configs = []
    conditions = {swift: _release_conditions(configs, swift) for swift in (True, False)}

    for file in code_result["details"]:
        if file["status"] != "PASS":
            details.append({"label": "源码解析不完整", "status": "NOT_VERIFIABLE",
                            "actual": file["label"] + " 无法读取或解析", "manual_check": UNKNOWN_ADVICE, "evidence": []})
            continue
        if not file.get("code_lines"):
            continue
        path = root / file["path"]
        suffix = path.suffix.lower()
        try:
            raw = (sources or {}).get(path)
            if raw is None:
                raw = path.read_text(encoding="utf-8-sig")
            masked = mask_source_comments(raw, suffix, mask_literals=True)
            code, unknown, _, broken = _prepare(masked, suffix == ".swift", conditions[suffix == ".swift"])
            if broken:
                raise LexicalError("编译条件不完整")
        except (LexicalError, OSError, RecursionError, UnicodeError):
            incomplete = True
            details.append({"label": "源码解析不完整", "status": "NOT_VERIFIABLE",
                            "actual": file["path"], "manual_check": UNKNOWN_ADVICE, "evidence": []})
            continue
        scanned += 1
        starts = [0] + [m.end() for m in re.finditer("\n", code)]
        if suffix != ".swift":
            for match in MACRO.finditer(code):
                unknown.update(range(bisect_right(starts, match.start()), bisect_right(starts, match.end())+1))
        for pos, state, api, reason, advice in _risks(code, suffix, raw):
            line = bisect_right(starts, pos)
            if line in unknown:
                state, reason, advice = "NOT_VERIFIABLE", "编译条件或宏展开不明", UNKNOWN_ADVICE
            # Never copy strings or unrelated arguments into a source excerpt.
            left = max(starts[line-1], pos-100)
            snippet = " ".join(code[left:pos+70].split("\n")[0].split())
            if len(snippet) > 120:
                snippet = snippet[-120:]
            point = {"path": file["path"], "line": line, "excerpt": snippet or api}
            details.append({"label": reason, "api": api, "status": state, "actual": f"{api} · {file['path']}:{line}",
                            "manual_check": advice, "evidence": [point]})

    if (incomplete or not scanned) and not any(d["label"] == "源码解析不完整" for d in details):
        details.append({"label": "检查范围", "status": "NOT_VERIFIABLE",
                        "actual": "源码范围或读取不完整" if incomplete else "无可扫描的有效源码",
                        "manual_check": UNKNOWN_ADVICE, "evidence": []})
    details.sort(key=lambda d: (-RANK[d["status"]], not d["evidence"], d["evidence"][0]["line"] if d["evidence"] else 0))
    status = details[0]["status"] if details else "PASS"
    evidence = [p for d in details for p in d["evidence"]]
    counts = Counter(d["status"] for d in details)
    if evidence:
        first = next(d for d in details if d["evidence"])
        display = f"{first['api']} · {Path(evidence[0]['path']).name[:55]}:{evidence[0]['line']}"
        actual = (f"主动终止 {counts['FAIL']} 处，潜在风险 {counts['WARN']} 处。首处 {display}。"
                  if status != "NOT_VERIFIABLE" else f"编译条件不明，需核对 {display}。")
        if status != "NOT_VERIFIABLE" and counts["NOT_VERIFIABLE"]:
            actual += "部分证据需复核。"
    elif details:
        actual = details[0]["actual"][:100] + "，需复核。"
    else:
        actual = f"已检查 {scanned} 个源码文件，未命中已覆盖的风险模式。"
    return {"id": "CRASH-001", "title": "闪退与主动退出风险", "status": status,
            "severity": {"PASS": "info", "FAIL": "high"}.get(status, "medium"),
            "expected": "业务代码不主动终止进程，异常与空值有可恢复的处理路径",
            "actual": actual, "evidence": evidence[:20], "details": details,
            "manual_check": " ".join(dict.fromkeys(d["manual_check"] for d in details)) or None}
