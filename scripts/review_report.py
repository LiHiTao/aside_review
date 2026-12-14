"""Bind the local product checks to the existing schema 2.0 audit report."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

if __package__:
    from .product_review import TITLES, analyze
    from .product_review.inventory import collect, text_file
    from .product_review.peers import LABELS
else:
    from product_review import TITLES, analyze
    from product_review.inventory import collect, text_file
    from product_review.peers import LABELS


@dataclass(frozen=True)
class ReviewInputs:
    peers: tuple[Path, ...] = ()
    listings: tuple[Path, ...] = ()
    description: Path | None = None
    feedback: Path | None = None

    @classmethod
    def from_args(cls, args, root):
        def resolve(path, *, directory=False):
            try:
                path = path.expanduser()
                if not directory and path.is_symlink():
                    raise ValueError(f"审核材料不能是符号链接，{path.name}")
                path = path.resolve(strict=True)
                if (directory and path.is_dir()) or (not directory and path.is_file()):
                    return path
            except (OSError, RuntimeError):
                pass
            raise ValueError(f"审核材料路径不存在或类型不正确，{path.name}")

        peers = tuple(dict.fromkeys(resolve(p, directory=True) for p in args.peer))
        listings = tuple(dict.fromkeys(resolve(p) for p in args.listing))
        description = resolve(args.description) if args.description else None
        feedback = resolve(args.feedback) if args.feedback else None
        if any(p.is_relative_to(root) or root.is_relative_to(p) for p in peers):
            raise ValueError("对照工程与待审目录不能相同或互相包含")
        if args.output_dir:
            output = args.output_dir.expanduser().resolve()
            if any(output.is_relative_to(p) for p in peers):
                raise ValueError("请将报告写到对照工程目录之外")
            suffixes = {"markdown": ("md",), "both": ("md", "json"), "all": ("md", "json", "pdf")}
            for ext in suffixes.get(args.format, (args.format,)):
                target = (output / f"ios-aside-review.{ext}").resolve()
                if target in (description, feedback, *listings) or any(target.is_relative_to(p) for p in peers):
                    raise ValueError("输出报告不能覆盖审核材料或写入对照目录")
        if description in listings or feedback in listings or (description and description == feedback):
            raise ValueError("送审描述、同类描述和历史反馈应使用不同文件")
        return cls(peers, listings, description, feedback)

    def supplemental_files(self):
        return self.listings + ((self.feedback,) if self.feedback else ())


def _read(path):
    try:
        text = text_file(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"无法读取审核材料 {path.name}，请使用不超过 4 MiB 的文本") from exc
    if not text.strip():
        raise ValueError(f"审核材料为空，{path.name}")
    return text


def _summary(findings):
    trust, peers, market = (findings[key] for key in TITLES)
    titles = list(dict.fromkeys(issue["title"] for issue in trust["items"]))
    first = "、".join(titles[:2]) or ("未命中" if trust["status"] == "PASS" else "材料不足")
    if len(titles) > 2:
        first += f"等 {len(titles)} 类"
    pairs = [p for p in peers["comparisons"] if p["status"] != "SKIPPED"]
    second = ("无独立对照" if not pairs else
              f"{len(pairs)} 组，{sum(p['status'] == 'WARN' for p in pairs)} 组多维重合，"
              f"{sum(p['status'] == 'NOT_VERIFIABLE' for p in pairs)} 组待核")
    categories = [item["title"] for item in market["items"] if item["status"] == "WARN" and "shared" not in item]
    third = {"PASS": "指定样本未命中", "NOT_VERIFIABLE": "描述或对照不足",
             "WARN": ("、".join(categories[:2]) or "同类任务重合") + "需复核"}[market["status"]]
    return f"5.6 {first}。4.3(a) {second}。4.3(b) {third}。"


def product_finding(root, inputs, ignored):
    def inventory(path):
        excluded = [p.relative_to(path).as_posix() for p in inputs.supplemental_files() if p.is_relative_to(path)]
        return collect(path, ignored=(*ignored, *excluded), compare_assets=bool(inputs.peers))

    project = inventory(root)
    if inputs.description:
        project["descriptions"] = [(inputs.description.name, 1, _read(inputs.description))]
    listings = [(f"对照 {n} · {p.name}", _read(p)) for n, p in enumerate(inputs.listings, 1)]
    notes = _read(inputs.feedback) if inputs.feedback else ""
    result = analyze(project, (inventory(peer) for peer in inputs.peers), notes, listings)
    findings = result["findings"]
    details = []
    for clause, item in findings.items():
        evidence = [{"path": point["path"], "line": point["line"], "excerpt": point["text"]}
                    for issue in item["items"] for point in issue["evidence"]]
        details.append({
            "id": "REVIEW-002", "clause": clause, "label": f"{clause} {TITLES[clause]}",
            "status": item["status"], "severity": "info" if item["status"] == "PASS" else "medium",
            "expected": TITLES[clause], "actual": item["summary"], "manual_check": item["manual"],
            "evidence": evidence, "observations": item["items"],
            **{key: item[key] for key in ("comparisons", "anchors") if key in item},
        })
    summary = _summary(findings)
    if result["has_feedback"]:
        summary += "另有历史反馈待核对。"
    return {
        "id": "REVIEW-002", "title": result["title"], "status": result["status"],
        "severity": "info" if result["status"] == "PASS" else "medium",
        "expected": "展示与交付一致，产品具有可验证的独立价值", "actual": summary,
        "manual_check": " ".join(item["manual"] for item in findings.values()),
        "details": details, "evidence": [point for d in details for point in d["evidence"]][:20],
        **{key: result[key] for key in ("coverage", "issues", "history", "has_feedback", "limits")},
    }


def review_markdown(finding):
    """Keep full peer metrics and actionable checks outside the compact PDF row."""
    lines = []
    for detail in finding["details"]:
        if not any(detail.get(k) for k in ("observations", "comparisons", "anchors")):
            continue
        lines.append(f"- {detail['clause']} 复核明细")
        for item in detail["observations"]:
            lines.append(f"    - {item['title']}。{item['detail']} {item['action']}")
        for pair in detail.get("comparisons", []):
            values = [f"{LABELS[key]} {m['coverage']:.1%}" if m["eligible"] else f"{LABELS[key]}样本不足"
                      for key, m in pair["metrics"].items()]
            lines.append(f"    - {pair['reference']} · {pair['status']} · " + "，".join(values + pair["reasons"]))
        for anchor in detail.get("anchors", []):
            desc, ui = anchor["description"], anchor["ui"]
            lines.append(f"    - 待实测短语 {anchor['label']} · `{desc['path']}:{desc['line']}` → `{ui['path']}:{ui['line']}`")
    if finding["has_feedback"]:
        lines.append("- 历史反馈仅用于复测，不代表当前版本仍存在相同问题。")
        lines.extend(f"  - 第 {t['line']} 行 · {t['label']}　{t['action']}" for t in finding["history"])
    lines.extend("- 输入缺口　" + gap for gap in finding["issues"])
    lines.append("- " + finding["limits"])
    return lines
