"""Link user-facing claims to nearby implementation. Never execute app code."""
from __future__ import annotations

from collections import defaultdict
import re

METHOD = re.compile(r"\bfunc\s+(\w+)\s*\([^{};]*\)[^{};]*\{|"
                    r"(?m:^[ \t]*[-+]\s*\([^)]+\)\s*(\w+)[^{};]*\{)")
ROUTE = re.compile(r"\b(?:if|guard)\b\s*([^{};]{1,240})\{")
GATE = re.compile(r"\b(?:isReview|isReviewer|isInReview|isReviewMode|isReviewing|inAppReview|"
                  r"reviewerMode|reviewMode|auditMode|hideForReview|showBM|hasBM|"
                  r"remote\w*(?:business|web|feature|social)(?:Enabled|Mode|Flag)?)\b", re.I)
SINK = re.compile(r"\b(?:rootViewController\s*=|setRootViewController\s*:|presentViewController\s*:|"
                  r"(?:present|pushViewController|switchRoot|openBusiness|showPaywall|openWebView)\s*\(|"
                  r"\w+\.load(?:Request)?\s*[(\:]|\w+\.isHidden\s*=)")
ENCRYPT = re.compile(r"\b(?:encrypt\w*|AES(?:[ -]?256)?|seal|ChaChaPoly|CCCrypt|SecKeyCreateEncryptedData)\b", re.I)
SENSITIVE_CLAIM = re.compile(r"Apple\s*Pay|(?:physical|local) hardware|(?:实物|硬件)购买|购买实物", re.I)
REWARD = re.compile(r"\b(?:reward|receive|get|earn|unlock|give|free|gift|coins?|credits?)\b|送|奖励|获得|领取|解锁", re.I)
RATING = re.compile(r"\b(?:rate us|review us|5[ -]?star[s]?|five[ -]?stars?|leave (?:an? )?(?:app store )?review)\b|五星|好评|给我们评分", re.I)
TASKS = [r"\bcompare\b|对比|比较", r"\bexport\b|导出", r"\bupload\b|上传",
         r"\bpublish\b|发布", r"\bgenerate\b|生成", r"\bsync\b|同步"]


def message_only(project, claim, methods):
    """An advertised action wired directly to a handler containing only a message."""
    task = next((p for p in TASKS if re.search(p, claim["text"], re.I)), None)
    if not task:
        return
    path, line = claim["path"], claim["line"]
    lines = project["code"][path].splitlines()
    stmt = lines[line-1]
    button = re.search(r"\b(?:let|var)\s+(\w+)\s*=\s*[\w.]*[Bb]utton\s*\(", stmt)
    if not button:
        return
    connected = re.search(rf"\b{button[1]}\.addTarget\(\s*self\s*,\s*action:\s*#selector\((\w+)",
                          "\n".join(lines[line-1:line+4]))
    if not connected or len(methods.get(connected[1], [])) != 1:
        return
    dest, code, start, impl = methods[connected[1]][0]
    toast = re.fullmatch(r"\s*(?:\w+\.)*(?:showInfo|showSuccess|showToast|toast)\s*\(\s*(?:\w+\s*:\s*)?\)\s*;?\s*", impl)
    if not toast or dest != path:
        return
    for listing, first, desc in project["descriptions"]:
        match = re.search(task, desc, re.I)
        if match:
            return [evidence(listing, first + desc.count("\n", 0, match.start()), "商店描述提及 " + match[0]),
                    claim, evidence(path, line + "\n".join(lines[line-1:line+4]).count("\n", 0, connected.start()),
                                    "绑定 " + connected[1]),
                    location(path, code, start+len(impl)-len(impl.lstrip()), "回调中仅见提示调用")]


def end_block(code, start):
    depth = 1
    for m in re.finditer(r"[{}]", code[start+1:]):
        depth += 1 if m[0] == "{" else -1
        if not depth:
            return start + 1 + m.start()
    return None


def evidence(path, line, text):
    return {"path": path, "line": line, "text": " ".join(text.split())[:130]}


def location(path, code, pos, description):
    return evidence(path, code.count("\n", 0, pos) + 1, description)


def misleading_negation(value):
    return re.search(r"\b(?:no|not|without|never|doesn.t|unavailable|unsupported|can't)\b|不(?:会|提供|支持|含|是|使用|赠)|无奖励", value, re.I)


def linked_calls(project, path, line, methods, distance=10):
    """Require a uniquely defined function and a call near the visible claim."""
    code = project["code"][path]
    window = "\n".join(code.splitlines()[line-1:line+distance])
    boundary = re.search(r"\n\s*(?:(?:private\s+|public\s+|static\s+)*func\b|(?:private\s+)?var\s+\w+\s*:)", window)
    if boundary:
        window = window[:boundary.start()]
    first = re.search(r"\b\w*[Bb]utton\s*\(", window.split("\n")[0])
    if first:
        opening = window.find("{", first.end())
        if opening == -1 or re.search(r"\b\w*[Bb]utton\s*\(", window[first.end():opening]):
            return
        end = end_block(window, opening)
        window = window[:end]
    for call in re.finditer(r"\b(\w+)\s*\(|\[\s*\w+\s+(\w+)\s*[:\]]", window):
        name = call[1] or call[2]
        if re.search(r"\bfunc\s*$", window[:call.start()]) or name not in methods:
            continue
        if len(methods[name]) == 1:
            yield name, evidence(path, line + window.count("\n", 0, call.start()), "调用 " + name), methods[name][0]


def direct_export(body):
    """Look for a serialized value written by the named export, not an unrelated file write."""
    if ENCRYPT.search(body):
        return None
    for m in re.finditer(r"\b(?:let|var)\s+(\w+)\s*=\s*([^;\n]{1,240})", body):
        if not re.search(r"\b(?:JSONEncoder|JSONSerialization|rawString|jsonData)\b|\.data\s*\(\s*using\s*:", m[2]):
            continue
        var = re.escape(m[1])
        write = re.search(rf"\b{var}\s*\.\s*write\s*\(", body[m.end():])
        if write and not re.search(rf"\b{var}\s*=", body[m.end():m.end()+write.start()]):
            return m.end()+write.start()
    csv = re.search(r"(?im)^.*\b(?:csv|csvString|csvContent)\b[^;\n]{0,70}\.write\s*\(", body)
    return csv.start() if csv else None


def check_trust(project):
    methods, items, uncertain = defaultdict(list), [], []
    seen = set()

    def add(key, title, detail, clues, action):
        if key in seen:
            return
        seen.add(key)
        unknown = any(c["line"] in project["conditional"].get(c["path"], ()) for c in clues)
        if unknown:
            detail += " 该路径涉及尚未解析的编译条件，需先核实 Release 是否包含。"
        (uncertain if unknown else items).append(
            dict(title=title, detail=detail, evidence=clues, action=action,
                 status="NOT_VERIFIABLE" if unknown else "WARN"))

    for path, code in project["code"].items():
        for func in METHOD.finditer(code):
            end = end_block(code, func.end()-1)
            if end is not None:
                methods[func[1] or func[2]].append((path, code, func.end(), code[func.end():end]))
        for m in ROUTE.finditer(code):
            end = end_block(code, m.end()-1)
            if end is None or not GATE.search(m[1]):
                continue
            sink = SINK.search(code, m.end(), end)
            if sink:
                add(("route", path, m.start()), "条件控制业务展示",
                    "审核状态或远程业务条件与页面切换、控件显隐或加载操作位于同一分支。关联 2.5.19 和 2.3.1(a)。",
                    [location(path, code, m.start(), "条件 " + m[1].strip()),
                     location(path, code, sink.start(), "分支内 " + sink[0])],
                    "比对送审版和普通用户的可用功能。移除隐藏或休眠功能，确保正式功能可供审核并如实说明。")
        for m in re.finditer(r"\b(?:if|guard)\s+(?:!\s*(?:remoteEnabled|isOnline|networkAvailable)|"
                             r"(?:isOffline|serverUnavailable)|(?:remoteEnabled|isOnline|networkAvailable)\s+else)\s*\{", code):
            end = end_block(code, m.end()-1)
            if end is None:
                continue
            success = re.search(r"(?:\.success\s*\(|\breturn\s+true\b)", code[m.end():end])
            local = re.search(r"\b(?:publishLocal|uploadLocal|queueOfflinePost|savePendingPost)\s*\(", code[m.end():end], re.I)
            if success and local and local.start() < success.start():
                add(("offline", path, m.start()), "离线保存后返回成功",
                    "离线分支在本地发布或排队后直接返回成功，需要核实上层如何展示。",
                    [location(path, code, m.start(), "离线分支"),
                     location(path, code, m.end()+local.start(), "本地操作 " + local[0]),
                     location(path, code, m.end()+success.start(), "成功返回")],
                    "断网复测，区分已保存、待发送和服务端确认成功。")

    for path, line, body in project["ui"]:
        claim = evidence(path, line, body)
        clauses = [piece for piece in re.split(r"[。！？!?\n•;；]|[.] +", body) if not misleading_negation(piece)]
        if not clauses:
            continue
        clues = message_only(project, claim, methods)
        if clues:
            add(("message", path, line), "商店承诺的操作仅见提示",
                "商店描述和按钮都提到该任务，绑定的回调只调用了提示方法。其他入口是否有实质实现仍需核对。",
                clues, "从该按钮进入，用两组输入复测是否生成对应结果，核对截图和商店描述与实际可用功能。")
        if any(RATING.search(piece) and REWARD.search(piece) for piece in clauses):
            add(("rating", path, line), "评价与利益绑定", "同一界面文案同时出现评价要求和奖励表述，需核对 5.6.3。",
                [claim], "实际检查奖励发放条件，确保任何评分或评论都不影响用户权益。")
        pay = any(SENSITIVE_CLAIM.search(piece) for piece in clauses)
        export = any(re.search(r"export|archive|导出|备份", piece, re.I) and
                     re.search(r"\bencrypted\b|AES-?256|加密", piece, re.I) for piece in clauses)
        if not pay and not export:
            continue
        for name, call, (dest, code, start, impl) in linked_calls(project, path, line, methods):
            if pay and re.search(r"(?:checkout|buy|order|purchase|pay|authorize)", name, re.I):
                store = re.search(r"\bimport\s+StoreKit\b|@import\s+StoreKit\b|\bStoreKit\.Product\b", code)
                purchase = re.search(r"\.\s*purchase\s*\(|\baddPayment\s*[:(]", impl)
                if not (store and purchase) or re.search(r"PKPayment(?:Request|Authorization)", impl):
                    continue
                credit = re.search(r"\b(?:credit|grant\w*|addCoins|addCredits|unlock\w*)\s*\(|\b(?:coins|tokens|credits)\s*\+=", impl[purchase.end():], re.I)
                clues = [claim, call, location(dest, code, start + purchase.start(), "StoreKit 文件中调用 " + purchase[0])]
                if credit:
                    clues.append(location(dest, code, start + purchase.end()+credit.start(), "后续数字权益操作 " + credit[0]))
                add(("pay", path, name), "购买文案与支付实现需核对",
                    "Apple Pay 或硬件购买文案附近调用的购买方法使用了内购接口。" +
                    ("同一方法后续有数字权益操作。" if credit else "实际交付内容还需确认。"), clues,
                    "在沙盒核对按钮、付款弹窗、当地价格和到账权益。按用户真正收到的商品说明支付方式和交付内容。")
            if export and re.search(r"export|archive|backup|share", name, re.I):
                write = direct_export(impl)
                if write is not None:
                    add(("export", path, name), "加密承诺与导出文件需核对",
                        "导出文案提及加密，关联方法中发现序列化结果直接写入，未识别到该方法内的加密步骤。",
                        [claim, call, location(dest, code, start+write, "序列化内容写入文件")],
                        "用测试数据导出并核对收件人实际取得的文件、加密范围和密钥要求。压缩或计算摘要本身不提供加密。")
    gaps = list(project["issues"])
    if not project["ui"]:
        gaps.append("没有可识别的界面文案")
    if not project["descriptions"]:
        gaps.append("缺少商店描述，无法交叉核对上架承诺")
    state = "WARN" if items else "NOT_VERIFIABLE" if gaps or uncertain else "PASS"
    summary = f"发现 {len(items)} 处待核对关联，{len(uncertain)} 处编译条件不明。"
    if gaps:
        summary += "资料缺口包括" + "、".join(gaps[:3]) + "。"
    return dict(status=state, summary=summary, items=items+uncertain,
                manual="复现购买与交付、用户评价、导出及离线提示，核对提交归档、远程行为、开发者身份和投诉退款记录。")
