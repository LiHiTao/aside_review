"""Local category and substantiation cues, with historical feedback kept separate."""
from __future__ import annotations

import re
import unicodedata

from .trust import evidence

# Anchors are illustrative examples, not a list of prohibited categories.
CATEGORIES = {
    "交友配对": r"\b(?:dating|matchmaking|find a date|meet singles|swipe to match)\b|交友|相亲|约会配对",
    "手电筒": r"\b(?:flashlights?|torch light)\b|手电筒",
    "音效": r"\b(?:sound effects?|soundboards?)\b|音效(?:库|板|合集|工具)",
    "壁纸": r"\bwallpapers?\b|壁纸|桌布",
    "简单计时": r"\b(?:(?:simple|basic|countdown|pomodoro|interval|focus|kitchen) timers?|stopwatch|timer app)\b|(?:倒计时|番茄钟|计时器|秒表)",
    "占卜": r"\b(?:fortune[- ]telling|horoscopes?|tarot|astrology)\b|占卜|算命|塔罗|星座运势",
}
NEGATED = re.compile(r"\b(?:not|never|without|no|unlike|rather than)\b(?:[ \w-]{0,22})$|(?:无|不含|不提供|不是|不做|并非).{0,7}$", re.I)
EXCLUDE = re.compile(r"\b(?:terms of service|terms of use|privacy policy|report abuse|prohibited|community guidelines)\b|使用条款|隐私政策|禁止发布", re.I)
BASICS = re.compile(r"\b(?:privacy|terms|camera|photos|device|subscription|app store|credits?|phone|"
                    r"settings|account|button|legal|support|open|free|create|download|profile|welcome|upload|data)\b")
WORDS = re.compile(r"[a-z]{3,}|[\u3400-\u9fff]")


def category_examples(rows, pattern, primary=False):
    result = []
    for path, line, value in rows:
        text = value[:240] if primary else value
        for match in re.finditer(pattern, text, re.I):
            start = max(text.rfind(x, 0, match.start()) for x in ".。!！?？\n")+1
            sentence = text[start:match.end()]
            if EXCLUDE.search(sentence) or NEGATED.search(text[start:match.start()]):
                continue
            begin, end = max(start, match.start()-52), match.end()+52
            fragment = ("…" if begin > start else "") + text[begin:end].strip() + ("…" if end < len(text) else "")
            result.append(evidence(path, line + text.count("\n", 0, match.start()), fragment))
            break
    return result


def phrases(value):
    for sentence in re.split(r"[^a-z\u3400-\u9fff ]", value.casefold()):
        words = WORDS.findall(sentence)
        for i, word in enumerate(words):
            chinese = len(word) == 1
            size = 4 if chinese else 2
            key = ("" if chinese else " ").join(words[i:i+size])
            if i+size <= len(words) and len(key) >= (4 if chinese else 10) and not BASICS.search(key):
                yield key


def anchors(project):
    """Propose paths for manual testing. Never award originality for a phrase."""
    listing = {}
    for path, line, value in project["descriptions"]:
        for n, row in enumerate(value.splitlines(), line):
            if EXCLUDE.search(row):
                continue
            for key in phrases(row):
                listing.setdefault(key, (path, n))
    found = {}
    for path, n, body in project["ui"]:
        if EXCLUDE.search(body) or len(body) > 150:
            continue
        for key in phrases(body):
            if key in listing and not any(prev["ui"]["path"] == path for prev in found.values()):
                found[key] = {"label": key, "description": evidence(*listing[key], key),
                              "ui": evidence(path, n, body)}
                break
        if len(found) == 3:
            break
    return list(found.values())


TASKS = {
    "扫描识别": r"\b(?:scan|scanning|recognize|barcode|ocr)\b|扫描|识别条码",
    "拍摄导入": r"\b(?:capture|photograph|import|take photos?)\b|拍摄|拍照|导入",
    "记录归档": r"\b(?:archives?|records?|journal|log(?!\s+(?:in|out|cabin))|catalog|recording)\b|归档|记录|建档",
    "搜索筛选": r"\b(?:search|filter|look up)\b|查找|筛选|搜索",
    "语音笔记": r"\b(?:voice notes?|dictate|dictation|spoken (?:\w+ )?notes?)\b|语音笔记|口述",
    "比较分析": r"\b(?:compare|comparison|side by side|analyze|analytics)\b|分析|比较|对比",
    "定时提醒": r"\b(?:remind\w*|schedule)\b|提醒|定时",
    "生成导出": r"\b(?:export|generate|pdf|csv)\b|生成|导出",
    "分享发布": r"\b(?:share|publish|post)\b|分享|发布",
}


def task_map(rows):
    return {task: hits[0] for task, pattern in TASKS.items()
            if (hits := category_examples(rows, pattern))}


def compare_listings(project, listings):
    """User-selected comparable products only. Shared generic verbs alone cannot establish copying."""
    target = task_map(project["descriptions"])
    visible = task_map(project["ui"])
    results = []
    for name, text in listings:
        other = task_map([(name, 1, text)])
        shared = [t for t in target if t in other and t in visible]
        extra = [t for t in target if t not in other and t in visible]
        # This is a prompt for manual evaluation, not a uniqueness score.
        enough = min(len(target.keys() & visible.keys()), len(other)) >= 3
        status = "NOT_VERIFIABLE" if not enough else "WARN" if len(shared) >= 3 else "PASS"
        facts = ("双方描述及目标界面共同提及" + "、".join(shared) + "。" if shared else "未找到双方描述及目标界面共同提及的任务。")
        if extra:
            facts += "目标描述和界面另提及" + "、".join(extra) + "，请复测对照是否也能完成。"
        if not enough:
            facts += "目标描述与界面能对应的任务或对照描述中的任务不足三类。"
        clues = []
        for task in shared[:3]:
            clues.extend([target[task], visible[task], other[task]])
        for task in extra[:2]:
            clues.extend([target[task], visible[task]])
        results.append(dict(title="同类描述对照 · " + name, status=status, shared=shared,
                            additional=extra, detail=facts, evidence=clues,
                            action="在两个产品中完成同一任务，保留输入、操作与最终结果。文案未提到的功能也可能存在。"))
    return results


def check_market(project, listings=()):
    leads, unclear = [], []
    for name, pattern in CATEGORIES.items():
        primary = category_examples(project["headlines"]+project["descriptions"], pattern, primary=True)
        visible = category_examples(project["ui"], pattern)
        separate = {c["path"] for c in visible}
        if not primary and len(separate) < 2:
            continue
        supported = bool(primary and visible and any(
            c["line"] not in project["conditional"].get(c["path"], ()) for c in visible))
        reason = ("商店标题或描述开头与界面均出现该品类线索，需要验证核心体验是否有实质改进。"
                  if supported else "仅有单侧线索或编译条件不明，无法核实该品类是否为产品核心用途。")
        (leads if supported else unclear).append(dict(
            title=name + "相关体验", detail=reason, status="WARN" if supported else "NOT_VERIFIABLE",
            evidence=primary[:1]+visible[:2],
            action="核对产品主任务。与已有产品使用相同输入，演示用户多完成了什么、结果如何更好。仅更换名称和视觉不足以证明改进。"))
    gaps = []
    if project["issues"]:
        gaps.append("工程输入不完整")
    if not any(len(t.strip()) >= 30 for _, _, t in project["descriptions"]):
        gaps.append("缺少足够的商店描述")
    if len({t for _, _, t in project["ui"]}) < 3:
        gaps.append("可识别的界面文案不足")
    pairs = compare_listings(project, listings)
    if not pairs:
        gaps.append("未指定同类产品描述")
    status = ("WARN" if leads or any(p["status"] == "WARN" for p in pairs)
              else "NOT_VERIFIABLE" if unclear or gaps or any(p["status"] == "NOT_VERIFIABLE" for p in pairs)
              else "PASS")
    summary = f"发现 {len(leads)} 类需验证差异的体验，{len(unclear)} 类证据不足。"
    if gaps:
        summary += "、".join(gaps) + "。"
    if pairs:
        summary += f"另核对 {len(pairs)} 份指定同类描述。"
    return dict(status=status, summary=summary + "未检索全商店或验证市场独特性。",
                items=leads+unclear+pairs, anchors=anchors(project),
                manual="核对实际截图、目标人群、用户输入、关键操作和最终产出。用在售同类产品对照验证独立价值，范围不限于示例品类。")


CLAUSES = re.compile(r"(?<![\d.])(5\.6(?:\.[1-4])?|4\.3(?:\s*(?:\(\s*[ab]\s*\)|[ab](?![a-z0-9_])))?|"
                     r"2\.5\.19|2\.3\.1(?:\(a\))?)(?!\d|\.\d)", re.I)


def feedback(raw):
    """Read only clause labels and review topics. Never copy private reviewer messages."""
    result = []
    for n, line in enumerate(unicodedata.normalize("NFKC", raw).splitlines(), 1):
        for hit in CLAUSES.finditer(line):
            key = re.sub(r"[()\s]", "", hit[0]).lower()
            if key in ("4.3a", "4.3b"):
                key = "4.3(" + key[-1] + ")"
            if key == "2.3.1a":
                key = "2.3.1(a)"
            if not any(item["label"] == key for item in result):
                result.append({"label": key, "line": n})
    screenshot = re.search(r"screenshots?|截图|截屏", raw, re.I)
    if screenshot:
        result.append({"label": "截图需人工核对", "line": raw.count("\n", 0, screenshot.start())+1})
    return result
