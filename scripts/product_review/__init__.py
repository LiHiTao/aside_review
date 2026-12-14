"""Local, read-only product trust and similarity checks for REVIEW-002."""
from __future__ import annotations

from .market import check_market, feedback
from .peers import compare
from .trust import check_trust

TITLES = {"5.6": "展示、交易与交付真实性", "4.3(a)": "多应用重复与模板复用", "4.3(b)": "同类产品的实质差异"}
RECHECK = {
    "4.3": "核对原始处理信息，分别复查产品重复与用户价值，不推定具体子款。",
    "4.3(a)": "对照历史提交与同类产品的主任务、素材和描述，核实是否需要合并版本。",
    "4.3(b)": "选取实际同类产品，用相同输入核对用户获得的不同结果。",
    "5.6": "逐项核实承诺、收费、交付和用户反馈，并检查审核路径与正常使用的一致性。",
    "5.6.1": "核对用户评价回复及隐私保护。",
    "5.6.2": "核实开发者主体、联系方式和服务提供方信息。",
    "5.6.3": "核对评分、搜索、推荐或奖励机制是否存在操纵。",
    "5.6.4": "回查投诉、退款、服务中断及修复记录。",
    "截图需人工核对": "逐张对照实际送审版本的可见内容、入口和结果，核对是否误导或涉及其他条款。",
}
BOUNDARY = ("只读静态预检。PASS 仅表示在已检查范围内未发现相应组合，WARN 提示复核，"
            "NOT_VERIFIABLE 表示材料不足。未核验实际提交包、线上配置、截图、账户历史或全部在售产品，结果不预测 Apple 决定。")


def analyze(project, peers=(), notes="", listings=()):
    trust = check_trust(project)
    related = compare(project, peers)
    related["manual"] = "按产品逐对核实核心任务、业务流程、素材来源及版本关系，确认是否应合并成同一应用。"
    findings = {"5.6": trust, "4.3(a)": related, "4.3(b)": check_market(project, listings)}
    history = feedback(notes)
    for topic in history:
        topic["action"] = RECHECK.get(topic["label"], "逐项核实新功能在送审构建中可访问且有完整说明。")
    states = {row["status"] for row in findings.values()}
    status = "WARN" if "WARN" in states else "NOT_VERIFIABLE" if "NOT_VERIFIABLE" in states or notes.strip() else "PASS"
    return {"id": "REVIEW-002", "title": "产品真实性与重复风险", "status": status,
            "project": project["name"], "coverage": {key: len(project[key]) for key in ("code", "ui", "descriptions", "assets")},
            "history": history, "has_feedback": bool(notes.strip()), "issues": project["issues"],
            "findings": findings, "limits": BOUNDARY}
