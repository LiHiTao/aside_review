"""Pairwise, first-party project comparisons. No I/O, no binary or store claims."""
from __future__ import annotations

import hashlib
import re
import unicodedata


# Local triage thresholds, measured in unique observations rather than lines.
MIN_COUNTS = {"code": 24, "ui": 6, "descriptions": 16, "assets": 4}
LABELS = {"code": "源码结构", "ui": "界面文案", "descriptions": "商店描述", "assets": "素材"}
THRESHOLD = 0.60
KEYWORDS = set("""
    func let var return if else guard while for in switch case break continue do catch
    try throw throws async await class struct enum protocol extension override static
    public private fileprivate internal final lazy get set as is nil true false self
    super import init default some where typedef void id BOOL YES NO const auto
    interface implementation end property synthesize
""".split())
TOKENS = re.compile(r"\w+|[^\w\s]")
WORD = re.compile(r"[\u3400-\u9fff]|[^\W\d_\u3400-\u9fff]+")
LEGAL = re.compile(
    r"\b(?:terms (?:of (?:use|service)|and conditions)|privacy policy|restore purchases?|"
    r"in.app purchases?|contact us|apple id|app store|all rights reserved|auto.renew)\b"
    r"|隐私政策|隐私协议|用户协议|服务条款|恢复购买|应用内购买|联系我们|自动续订",
    re.I,
)
GENERIC_UI = re.compile(
    r"(?:get started|learn more|try again|save changes|clear all data|sign (?:in|up|out)|"
    r"take photo|choose photo|photo library|camera access|delete account|are you sure|"
    r"coming soon|no results|something went wrong|开始使用|保存更改|清除数据|删除账户|重新尝试)"
)
COMMON_FILE = re.compile(
    r"(?:^|/)(?:(?:app|scene)delegate|launchscreen|storekitmanager|permissionmanager|"
    r"iapmanager|privacy(?:policy)?(?:view)?|termsof(?:use|service)(?:view)?)\.",
    re.I,
)
DECORATION = re.compile(
    r"(?:^|/)(?:appicon|icons?|placeholders?|logo|splash|launch(?:image|screen)?|"
    r"defaultavatar|background|back|close|loading|chevron|tabbar)(?:[._/@\d-]|$)", re.I,
)


def _code_index(sources):
    """Normalize identifiers and numbers. Start one window per useful line, never cross files."""
    index = {}
    for path, source in sorted(sources.items()):
        if COMMON_FILE.search(path):
            continue
        tokens, starts = [], []
        for line, text in enumerate(source.splitlines(), 1):
            if not text.strip() or re.match(r"\s*(?:import\b|#|@import\b)", text):
                continue
            parts = TOKENS.findall(text)
            if len(parts) >= 3:
                starts.append((len(tokens), line))
            for part in parts:
                if part.isidentifier() and part not in KEYWORDS:
                    part = "_"
                elif part.isdecimal():
                    part = "0"
                tokens.append(part)
        for pos, line in starts:
            window = tokens[pos:pos + 36]
            if len(window) == 36 and len(set(window)) >= 8:
                key = hashlib.blake2b(" ".join(window).encode(), digest_size=16).digest()
                index.setdefault(key, (path, line, "相同的归一化源码结构窗口"))
    return index


def _text_index(rows, *, description=False):
    index = {}
    for path, line, text in rows:
        if COMMON_FILE.search(path):
            continue
        for offset, raw in enumerate(text.splitlines()):
            cleaned = re.sub(r"https?://\S+|(?<!\S)\S+@\S+", "", unicodedata.normalize("NFKC", raw).casefold())
            sentences = re.split(r"(?<=[。！？!?])|(?<=\.)\s+", cleaned) if description else [cleaned]
            for sentence in sentences:
                if LEGAL.search(sentence):
                    continue
                words = WORD.findall(sentence)
                if description:
                    for start in range(len(words) - 4):
                        key = " ".join(words[start:start + 5])
                        index.setdefault(key, (path, line + offset, key[:90]))
                else:
                    key = " ".join(words)
                    size = len("".join(words))
                    minimum = 4 if re.search(r"[\u3400-\u9fff]", key) else 8
                    label = key.replace(" ", "") if minimum == 4 else key
                    if len(words) >= 2 and size >= minimum and not GENERIC_UI.fullmatch(label):
                        index.setdefault(key, (path, line + offset, key[:90]))
    return index


def _index(project):
    assets = {}
    for path, digest in sorted(project["assets"].items()):
        if digest and not DECORATION.search(path):
            assets.setdefault(digest, (path, 1, "素材 SHA-256 一致"))
    return {"code": _code_index(project["code"]), "ui": _text_index(project["ui"]),
            "descriptions": _text_index(project["descriptions"], description=True),
            "assets": assets}


def _identity(target, reference):
    bundles = [(project.get("bundle") or "").strip().casefold() for project in (target, reference)]
    if not all(re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", value) for value in bundles):
        return "unknown"
    # A lab signing identity shared by different apps cannot establish version lineage.
    if any(b == "com.lhtdev.test" or "placeholder" in b.split(".") for b in bundles):
        return "unknown"
    return "same" if bundles[0] == bundles[1] else "different"


def _pair(target, source, ref):
    identity = _identity(target, ref)
    result = {"reference": ref["name"], "identity": identity, "status": "SKIPPED",
              "reasons": [], "signals": [], "metrics": {}}
    if identity == "same":
        result["reasons"].append("Bundle ID 相同，按同一应用版本排除")
        return result, []
    other = _index(ref)
    evidence = []
    for dimension, minimum in MIN_COUNTS.items():
        a, b = source[dimension], other[dimension]
        shared = a.keys() & b.keys()
        eligible = min(len(a), len(b)) >= minimum
        coverage = len(shared) / max(1, len(a), len(b))
        hit = eligible and coverage >= THRESHOLD
        result["metrics"][dimension] = {
            "target": len(a), "reference": len(b), "shared": len(shared),
            "eligible": eligible, "coverage": coverage, "hit": hit,
        }
        if hit:
            result["signals"].append(dimension)
            key = next(k for k in a if k in shared)
            for name, (path, line, text) in [("目标", a[key]), (ref["name"], b[key])]:
                evidence.append({"path": path, "line": line, "text": f"【{name} · {LABELS[dimension]}】{text}"})
    reasons = result["reasons"]
    if identity == "unknown":
        reasons.append("至少一方缺少可确认的 Bundle ID，或仍为实验室、占位标识")
    if target["issues"] or ref["issues"]:
        reasons.append("读取不完整")
    if sum(metric["eligible"] for metric in result["metrics"].values()) < 2:
        reasons.append("两侧均满足样本下限的维度不足两项")
    result["status"] = "NOT_VERIFIABLE" if reasons else "WARN" if len(result["signals"]) >= 2 else "PASS"
    return result, evidence


def compare(target, references):
    """No pooling of weak signals across different applications."""
    source = None
    comparisons, items = [], []
    for reference in references:
        if source is None:
            source = _index(target)
        pair, evidence = _pair(target, source, reference)
        comparisons.append(pair)
        if pair["status"] in {"SKIPPED", "PASS"}:
            continue
        facts = [f"{LABELS[k]}重合 {m['shared']}/{max(m['target'], m['reference'])}（{m['coverage']:.1%}）"
                 for k, m in pair["metrics"].items() if m["hit"]]
        items.append({
            "title": f"对照 {pair['reference']} · " + ("多维重合" if pair["status"] == "WARN" else "证据不足"),
            "detail": "，".join(pair["reasons"] + facts) + "。",
            "evidence": evidence,
            "action": ("核对两款产品的核心任务、交付内容及上架主体。若仅为同一产品的不同版本，优先评估合并。"
                       if pair["status"] == "WARN" else "核实两个应用的 Bundle ID 和完整的第一方工程、商店描述、素材后重比。"),
        })
    active = [c for c in comparisons if c["status"] != "SKIPPED"]
    warnings = sum(c["status"] == "WARN" for c in active)
    unknown = sum(c["status"] == "NOT_VERIFIABLE" for c in active)
    if not active:
        items.append({"title": "缺少独立对照", "detail": "未提供对照工程，或对照均为同一 Bundle ID。",
                      "evidence": [], "action": "提供其他 Bundle ID 的本地第一方工程进行对照。"})
    return {
        "status": "WARN" if warnings else "NOT_VERIFIABLE" if unknown or not active else "PASS",
        "summary": (f"对照 {len(active)} 个工程，排除同一 Bundle ID {len(comparisons) - len(active)} 个，"
                    f"多维重合 {warnings} 个，资料不足 {unknown} 个。仅限本地样本，未比对商店二进制。"),
        "items": items, "comparisons": comparisons,
    }
