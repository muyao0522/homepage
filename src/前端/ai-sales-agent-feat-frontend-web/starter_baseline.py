# -*- coding: utf-8 -*-
"""Weak starter baseline: detect business risks from changes, then predict outcome."""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

CATEGORIES = ["budget", "decision_chain", "competition", "timeline", "relationship"]
PATTERNS = {
    "budget": r"预算|审批|额度|上会|跨年|冻结|费用|报价",
    "decision_chain": r"决策人|决策链|评审|法务|采购|拍板|回避|审批角色",
    "competition": r"竞品|友商|比价|自研|选型|价格",
    "timeline": r"进度|延期|延迟|里程碑|时间|周期|优先级",
    "relationship": r"关键人|调岗|口头支持|会议取消|态度|响应|推动人",
}


def read_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def detect(feature: dict) -> dict:
    text = " ".join(
        [str(c.get("new", "")) + " " + str(c.get("evidence", "")) for c in feature.get("changes", [])]
        + [str(x) for x in feature.get("new_facts", [])]
    )
    risks = {}
    for category in CATEGORIES:
        hit = bool(re.search(PATTERNS[category], text))
        evidence = []
        if hit:
            for change in feature.get("changes", [])[-3:]:
                quote = str(change.get("evidence") or "").strip()
                if quote:
                    evidence.append({"seq": feature["seq"], "field": change.get("field"), "quote": quote[:300]})
                    break
        risks[category] = {
            "status": "present" if hit else "absent",
            "level": "medium" if hit else "low",
            "claim": "规则命中" if hit else "未命中",
            "evidence": evidence,
            "gaps": [],
        }
    return {
        "case_id": feature["case_id"],
        "seq": feature["seq"],
        "context": {"stage": feature.get("stage_after"), "cadence": feature.get("cadence", {})},
        "risks": risks,
    }


def predict_risk(feature: dict) -> dict:
    return detect(feature)


def predict_outcome(risk: dict) -> str:
    return outcome(risk)


def outcome(risk: dict) -> str:
    present = [k for k, v in risk["risks"].items() if v["status"] == "present"]
    if len(present) >= 2:
        return "丢单"
    if present:
        return "停滞"
    return "赢单"


def main():
    default_root = Path(__file__).resolve().parent / "02_学生测试集"
    if not default_root.exists():
        default_root = Path(__file__).resolve().parent / "01b_学生测试集"
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else default_root
    features = []
    for path in sorted(root.glob("case_*/features.jsonl")):
        features.extend(read_jsonl(path))
    risk_path = Path("risk_predictions.jsonl")
    out_path = Path("outcome_predictions.csv")
    with risk_path.open("w", encoding="utf-8") as fh:
        for feature in features:
            fh.write(json.dumps(detect(feature), ensure_ascii=False) + "\n")
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["case_id", "seq", "pred_outcome", "prob_win"])
        for feature in features:
            risk = detect(feature)
            writer.writerow([feature["case_id"], feature["seq"], outcome(risk), ""])
    print("wrote", risk_path, out_path)


if __name__ == "__main__":
    main()
