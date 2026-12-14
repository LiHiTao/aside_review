"""Collect first-party source, UI, metadata and assets without executing project code."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import stat
from xml.parsers.expat import ExpatError

SKIP = set("""pods carthage deriveddata build packages sourcepackages checkouts node_modules
vendor vendors thirdparty third_party third-party external dependencies xcuserdata
swiftshield-output generated mocks snapshots fixtures tests uitests preview tools
fastlane_tmp prototype prototypes screenshots legal legal-static agreements docs
productdocs example examples""".split())
MEDIA = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".svg"}
LIMIT = 4 * 1024 * 1024
OPEN = re.compile(r'''//|/\*|(?P<raw>#*)(?P<quote>"""|"|')''')
UI = re.compile(
    r"(?:(?:\b(?:Text|Button|Label|TextField|Section|NavigationLink|Menu|Toggle|"
    r"Picker|GroupBox|Alert|Link|setTitle|navigationTitle|alert|confirmationDialog|NSLocalizedString)\s*\(\s*"
    r"(?:verbatim\s*:\s*)?)|(?:\b(?:text|title|subtitle|message|headline|caption|placeholder|prompt|label|setText|setTitle)"
    r"\s*[:=]\s*))[^{};\n]{0,90}$", re.I)
BUNDLE = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
RELEASE = re.compile(r'buildSettings\s*=\s*\{([^{}]*)\};\s*name\s*=\s*"?Release"?\s*;')
SETTING = re.compile(r'(?m)^\s*PRODUCT_BUNDLE_IDENTIFIER\s*=\s*"?([^";\n]+)"?\s*(?:;|$)')
DESC_NAME = re.compile(r"(?:app[_-]?)?description(?:[._-][\w-]+)?\.(?:txt|md)$", re.I)


def masked(text):
    return re.sub(r"[^\n]", " ", text)


def lex(raw):
    """Blank comments and literals while retaining their original source offsets."""
    chunks, literals, i = [], [], 0
    malformed = False
    while True:
        match = OPEN.search(raw, i)
        if not match:
            chunks.append(raw[i:])
            break
        start = match.start()
        chunks.append(raw[i:start])
        i = match.end()
        if match[0] == "//":
            end = raw.find("\n", i)
            i = len(raw) if end < 0 else end
        elif match[0] == "/*":
            depth = 1
            while i < len(raw) and depth:
                if raw.startswith("/*", i):
                    depth += 1
                    i += 2
                elif raw.startswith("*/", i):
                    depth -= 1
                    i += 2
                else:
                    i += 1
            malformed |= bool(depth)
        else:
            quote, hashes = match["quote"], match["raw"]
            delimiter = quote + hashes
            body = i
            while i < len(raw):
                if raw.startswith("\\" + hashes, i):
                    i += 2 + len(hashes)
                elif raw.startswith(delimiter, i):
                    if quote.startswith('"'):
                        literals.append((start, raw[body:i]))
                    i += len(delimiter)
                    break
                else:
                    i += 1
            else:
                malformed = True
        chunks.append(masked(raw[start:i]))
    return "".join(chunks), literals, malformed


def release_flag(configs):
    # Only literal Release build settings can rule out a debug-only branch.
    results = []
    for config in configs:
        for m in RELEASE.finditer(config):
            settings = m[1]
            flags = " ".join(re.findall(r'(?:SWIFT_ACTIVE_COMPILATION_CONDITIONS|GCC_PREPROCESSOR_DEFINITIONS)\s*=([^;]*);', settings))
            header = config[config.rfind("{", 0, m.start()):m.start()]
            if re.search(r'\bDEBUG\b', flags):
                results.append(True)
            elif '$(' in flags or 'baseConfigurationReference' in header:
                results.append(None)
            else:
                results.append(False)
    return results[0] if results and len(set(results)) == 1 else None


def branches(code, debug):
    stack, current, lines, unknown, excluded = [], True, [], set(), set()
    for n, line in enumerate(code.splitlines(keepends=True), 1):
        m = re.match(r"\s*#\s*(if|ifdef|ifndef|elseif|elif|else|endif)\b(.*)", line)
        if m:
            kind, exp = m[1], re.sub(r'\s+', '', m[2])
            if kind in ("if", "ifdef", "ifndef"):
                val = {"DEBUG": debug, "defined(DEBUG)": debug, "!DEBUG": None if debug is None else not debug,
                       "false": False, "0": False, "true": True, "1": True}.get(exp)
                if kind == "ifndef" and val is not None:
                    val = not val
                stack.append((current, val))
                current = False if current is False or val is False else None if current is None else val
            elif stack and kind == "endif":
                current = stack.pop()[0]
            elif stack:
                outer, taken = stack[-1]
                current = False if outer is False or taken is True else None
                if kind == "else" and taken is False:
                    current = outer
                stack[-1] = (outer, True if taken is True else None)
            else:
                return code, set(), set(), True
        if current is None:
            unknown.add(n)
        if current is False:
            excluded.add(n)
        lines.append(masked(line) if m or current is False else line)
    return "".join(lines), unknown, excluded, bool(stack)


def source(project, path, text, debug):
    code, literals, broken = lex(text)
    code, uncertain, excluded, unbalanced = branches(code, debug)
    if broken or unbalanced:
        project["issues"].append(path + " 存在未闭合的词法或条件结构")
    project["code"][path] = code
    project["conditional"][path] = uncertain
    last = 0
    line = 1
    for offset, body in literals:
        line += text.count("\n", last, offset)
        last = offset
        if line in excluded or len(body) > 800 or not body.strip():
            continue
        prefix = code[max(0, offset-180):offset].rstrip()
        if UI.search(prefix) and not re.search(r"(?:systemImage|image|icon|identifier|url|comment)\s*:\s*@?$", prefix, re.I):
            project["ui"].append((path, line, body.strip()))


def excluded_dir(name):
    key = name.lower()
    return (name.startswith(".") or key in SKIP or key.endswith(
        ("tests", ".framework", ".xcframework", ".appiconset", ".bundle", ".xcarchive", ".dsym"))
        or key.startswith(("stitch_", "prototype-")))


def digest(p):
    sha = hashlib.sha256()
    with p.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def text_file(p):
    p = Path(p)
    info = p.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("请提供常规文本文件")
    if info.st_size > LIMIT:
        raise ValueError("文本文件超过 4 MiB")
    with p.open("rb") as handle:
        raw = handle.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("文本文件超过 4 MiB")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if b"\x00" in raw:
        raise ValueError("文本文件含二进制数据")
    return raw.decode("utf-8-sig")


def metadata(data, path, raw):
    config = json.loads(raw)
    if not isinstance(config, dict):
        raise ValueError("invalid config")
    for parent, field, dest in ((config, 'app_info_localizations', 'headlines'),
                                 (config.get("version"), 'localizations', 'descriptions'),
                                 ({"fixed": [config]}, 'fixed', 'descriptions')):
        rows = parent.get(field) if isinstance(parent, dict) else None
        if isinstance(rows, dict):
            rows = list(rows.values())
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in (("name", "subtitle") if dest == "headlines" else ("description", "app_description")):
                value = row.get(key)
                if isinstance(value, str) and value.strip():
                    pos = raw.find(json.dumps(value, ensure_ascii=False))
                    data[dest].append((path, raw.count("\n", 0, pos) + 1 if pos >= 0 else 1, value.strip()))


def collect(root, ignored=(), *, compare_assets=True):
    """Exclude custom basenames anywhere and multi-part paths only below this root."""
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("需要工程目录")
    exclusions = {Path(item).as_posix() for item in ignored if str(item).strip()}
    result = dict(name=root.name, bundle="", code={}, conditional={}, ui=[], issues=[],
                  descriptions=[], headlines=[], assets={})
    ids, release_ids, configs, sources = set(), set(), [], []
    def unreadable(_):
        result["issues"].append("存在无法遍历的目录")

    for folder, dirs, files in os.walk(root, onerror=unreadable):
        parent = Path(folder)
        relative = parent.relative_to(root)
        dirs[:] = sorted(d for d in dirs if not excluded_dir(d)
                         and d not in exclusions and (relative / d).as_posix() not in exclusions
                         and not (parent / d).is_symlink())
        for name in sorted(files):
            path = parent / name
            ext, lower = path.suffix.lower(), name.lower()
            rel = (relative / name).as_posix()
            if name.startswith(".") or name in exclusions or rel in exclusions or path.is_symlink():
                continue
            parts = rel.lower().split("/")
            try:
                if not path.is_file():
                    continue
                if ext in {".swift", ".m", ".mm"} and not lower.endswith((".generated.swift", "tests.swift")):
                    sources.append((rel, text_file(path)))
                elif lower == "project.pbxproj" or ext == ".xcconfig":
                    raw = text_file(path)
                    if lower == "project.pbxproj":
                        configs.append(raw)
                        for settings in RELEASE.findall(raw):
                            release_ids.update(v.strip() for v in SETTING.findall(settings))
                    ids.update(v.strip() for v in SETTING.findall(raw))
                elif lower == "info.plist" and path.stat().st_size <= LIMIT:
                    pl = plistlib.loads(path.read_bytes())
                    if isinstance(pl, dict) and isinstance(pl.get("CFBundleIdentifier"), str) and BUNDLE.fullmatch(pl["CFBundleIdentifier"]):
                        ids.add(pl["CFBundleIdentifier"])
                elif lower == "app_store_config.json":
                    metadata(result, rel, text_file(path))
                elif DESC_NAME.fullmatch(lower) or (ext == ".txt" and
                        (parts[-2:-1] == ["descriptions"] or (parts[-2:-1] == ["metadata"]
                         and re.fullmatch(r"[a-z]{2}(?:-[a-z]{2,4})?\.txt", lower)))):
                    raw = text_file(path)
                    if raw.strip():
                        result["descriptions"].append((rel, 1, raw))
                elif compare_assets and ext in MEDIA and ("assets" in parts or "resources" in parts or "images" in parts
                                       or any(x.endswith(".xcassets") for x in parts)) and path.stat().st_size >= 4096:
                    result["assets"][rel] = digest(path)
            except (OSError, UnicodeError, ValueError, plistlib.InvalidFileException, ExpatError, RecursionError):
                result["issues"].append(rel + " 无法完整读取或解析")
    ids = {v for v in (release_ids or ids) if not v.lower().endswith(("tests", "uitests"))}
    if len(ids) == 1 and BUNDLE.fullmatch(next(iter(ids))):
        result["bundle"] = next(iter(ids))
    debug = release_flag(configs)
    for path, text in sources:
        source(result, path, text, debug)
    if not any(code.strip() for code in result["code"].values()):
        result["issues"].append("未读取到有效 Swift 或 Objective-C 源码")
    return result
