# -*- coding: utf-8 -*-
"""Student pipeline contract.

Replace the two functions with your models, but keep the interface:
features -> detect_risk -> predict_outcome(risk_snapshot).
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from starter_baseline import predict_risk as baseline_predict_risk
from agent_b.outcome_agent import predict_outcome, validate_risk_snapshot


def predict_risk(feature):
    snapshot = baseline_predict_risk(feature)
    validate_risk_snapshot(snapshot, allow_gold=False)
    return snapshot


def main() -> None:
    root = Path(__file__).resolve().parent / "02_学生测试集"
    if not root.exists():
        root = Path(__file__).resolve().parent / "01b_学生测试集"
    features = []
    for path in sorted(root.glob("case_*/features.jsonl")):
        features.extend(
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )

    risks = []
    with Path("risk_predictions.jsonl").open("w", encoding="utf-8") as fh:
        for feature in features:
            snapshot = predict_risk(feature)
            risks.append(snapshot)
            fh.write(json.dumps(snapshot, ensure_ascii=False) + "\n")

    with Path("outcome_predictions.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["case_id", "seq", "pred_outcome", "prob_win"])
        for risk in risks:
            res = predict_outcome(risk)
            writer.writerow([risk["case_id"], risk["seq"], res["pred_outcome"], res["prob_win"]])
    print("wrote risk_predictions.jsonl and outcome_predictions.csv")


if __name__ == "__main__":
    main()