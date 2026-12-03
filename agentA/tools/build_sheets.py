# -*- coding: utf-8 -*-
"""生成「商单 / 风险单」：把逐帧变化整理成两张可回溯的单据。

    python -m tools.build_sheets --case <测试数据>/北科大_商机风险诊断_学生包_V3_6+2/01_训练集/case_02
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.rule_judge_adapter import judge_case, normalize_snapshots  # noqa: E402
from src.memory.loader import load_case  # noqa: E402

# 商单的 9 个项：每个项覆盖哪些原始字段前缀（合计覆盖数据中出现的全部 26 个前缀）
ITEMS = [
    {"key": "requirements", "label": "需求与范围", "prefixes": ["requirements", "exclusions", "priority", "applications"]},
    {"key": "solution", "label": "方案与价值", "prefixes": ["solution", "functions", "success_metrics"]},
    {"key": "budget", "label": "预算与费用", "prefixes": ["budget"]},
    {"key": "decision", "label": "决策与流程", "prefixes": ["decision", "stakeholders"]},
    {"key": "competition", "label": "竞争与选型", "prefixes": ["competition"]},
    {"key": "timeline", "label": "时间与节奏", "prefixes": ["timeline"]},
    {"key": "relationship", "label": "关系与角色",
     "prefixes": ["attitudes", "support", "exec_focus", "exec_review", "exec_accept", "contact"]},
    {"key": "technical", "label": "技术验证与集成",
     "prefixes": ["verification", "acceptance", "integration", "integration_points"]},
    {"key": "commercial", "label": "商务与交付",
     "prefixes": ["procurement", "contract", "delivery", "expansion"]},
]
PREFIX_TO_ITEM = {p: it["key"] for it in ITEMS for p in it["prefixes"]}

RISK_CN = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争",
           "timeline": "时间进度", "relationship": "客户关系"}


def build_deal_sheet(case_dir: Path) -> Dict[str, Any]:
    frames, _ = load_case(case_dir)
    items: Dict[str, Any] = {
        it["key"]: {
            "key": it["key"], "label": it["label"], "prefixes": it["prefixes"],
            "first_seq": None, "last_seq": None, "current_version": 0, "versions": [],
            "_last_value": {},
        }
        for it in ITEMS
    }

    for frame in frames:
        for ch in frame.changes:
            item_key = PREFIX_TO_ITEM.get(ch.group)
            if item_key is None:          # 未归类的字段不丢弃，进 technical 之外的兜底
                item_key = "technical"
            item = items[item_key]
            prev_value = item["_last_value"].get(ch.field)
            if prev_value is None:
                change = "added"
            elif prev_value == ch.new_text:
                change = "confirmed"
            else:
                change = "updated"
            version = item["current_version"] + 1
            entry = {
                "version": version,
                "version_id": f"{frame.case_id}/{item_key}/{version}",
                "seq": frame.seq,
                "date": frame.date,
                "field": ch.field,
                "label": ch.label,
                "value": ch.new_raw,
                "value_text": ch.new_text,
                "quote": ch.quote,
                "change": change,
                "prev_version": version - 1 if version > 1 else None,
                "superseded_by": None,
            }
            if item["versions"]:
                item["versions"][-1]["superseded_by"] = version
            item["versions"].append(entry)
            item["current_version"] = version
            item["_last_value"][ch.field] = ch.new_text
            item["first_seq"] = item["first_seq"] or frame.seq
            item["last_seq"] = frame.seq

    for item in items.values():
        item.pop("_last_value", None)

    now = _dt.datetime.now().isoformat(timespec="seconds")
    return {
        "schema_version": "deal_sheet_v1",
        "case_id": frames[0].case_id,
        "created_at": now,
        "updated_at": now,
        "source": {"frames": len(frames), "last_seq": frames[-1].seq},
        "items": items,
    }


def build_risk_sheet(case_dir: Path) -> Dict[str, Any]:
    snaps = normalize_snapshots(judge_case(case_dir))
    case_id = snaps[0]["case_id"]
    items: Dict[str, Any] = {}

    for cat in ["budget", "decision_chain", "competition", "timeline", "relationship"]:
        history = []
        last_status = None
        onset = None
        current = None
        for snap in snaps:
            obj = snap["risks"][cat]
            status = obj["status"]
            if status != last_status:
                history.append({"seq": int(snap["seq"]), "status": status, "level": obj["level"]})
                last_status = status
            if onset is None and status == "present":
                onset = int(snap["seq"])
            current = obj

        items[cat] = {
            "risk_type": cat,
            "label": RISK_CN[cat],
            "status": current["status"],
            "level": current["level"],
            "onset_seq": onset,
            "evidence": current.get("evidence") or [],
            "basis": current.get("claim") or "",
            "gaps": current.get("gaps") or [],
            "history": history,
            "resolved": None,
        }

    return {
        "schema_version": "risk_sheet_v1",
        "case_id": case_id,
        "rule_version": "risk_judge_v1",
        "updated_seq": int(snaps[-1]["seq"]),
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "items": items,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out-deal", default=None)
    ap.add_argument("--out-risk", default=None)
    args = ap.parse_args()

    case_dir = Path(args.case)
    deal = build_deal_sheet(case_dir)
    risk = build_risk_sheet(case_dir)

    out_deal = Path(args.out_deal or ROOT / "examples" / f"deal_sheet_{deal['case_id']}.json")
    out_risk = Path(args.out_risk or ROOT / "examples" / f"risk_sheet_{deal['case_id']}.json")
    out_deal.write_text(json.dumps(deal, ensure_ascii=False, indent=2), encoding="utf-8")
    out_risk.write_text(json.dumps(risk, ensure_ascii=False, indent=2), encoding="utf-8")

    versions = sum(it["current_version"] for it in deal["items"].values())
    print(f"商单：{len(deal['items'])} 个项，{versions} 条版本记录 -> {out_deal}")
    print(f"风险单：{len(risk['items'])} 项，onset={ {k: v['onset_seq'] for k, v in risk['items'].items()} } -> {out_risk}")


if __name__ == "__main__":
    main()
