# -*- coding: utf-8 -*-
"""Evaluate Risk-only, Outcome-only (gold risk), and End-to-end.

Usage:
    python evaluate.py --answers 02_答案 \
        --pipeline run_pipeline.py

or, if the student already produced files:
    python evaluate.py --answers 02_答案 \
        --risk risk_predictions.jsonl --outcome outcome_predictions.csv
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
from collections import Counter
from pathlib import Path

CATEGORIES = ["budget", "decision_chain", "competition", "timeline", "relationship"]
OUTCOMES = ["赢单", "丢单", "停滞", "暂停", "延期"]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(path.open(encoding="utf-8")))


def macro_f1(truth: list[str], pred: list[str], classes: list[str]) -> float:
    scores = []
    for c in classes:
        tp = sum(1 for t, p in zip(truth, pred) if t == c and p == c)
        fp = sum(1 for t, p in zip(truth, pred) if t != c and p == c)
        fn = sum(1 for t, p in zip(truth, pred) if t == c and p != c)
        scores.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return sum(scores) / len(scores)


def load_truth(answer_dir: Path) -> tuple[dict, dict, dict]:
    risk, outcome, features = {}, {}, {}
    for path in answer_dir.glob("case_*/risk_labels.jsonl"):
        for row in read_jsonl(path):
            risk[(row["case_id"], int(row["seq"]))] = row["risks"]
    for path in answer_dir.glob("case_*/outcome_labels.jsonl"):
        for row in read_jsonl(path):
            outcome[(row["case_id"], int(row["seq"]))] = row["final_outcome"]
    for path in answer_dir.glob("case_*/features.jsonl"):
        for row in read_jsonl(path):
            features[(row["case_id"], int(row["seq"]))] = row
    return risk, outcome, features


def risk_metrics(truth: dict, predictions: list[dict]) -> None:
    pred = {(row["case_id"], int(row["seq"])): row.get("risks", {}) for row in predictions}
    print("\n== Risk-only ==")
    for category in CATEGORIES:
        tp = fp = fn = 0
        for key, real in truth.items():
            real_present = real.get(category, {}).get("status") == "present"
            got = pred.get(key, {}).get(category, {})
            got_present = got.get("status") == "present"
            if real_present and got_present:
                tp += 1
            elif got_present:
                fp += 1
            elif real_present:
                fn += 1
        precision = 0.0 if tp + fp == 0 else tp / (tp + fp)
        recall = 0.0 if tp + fn == 0 else tp / (tp + fn)
        f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        print(f"{category:16s} P={precision:.3f} R={recall:.3f} F1={f1:.3f} tp={tp} fp={fp} fn={fn}")


def outcome_metrics(truth: dict, predictions: list[dict], mode: str) -> None:
    pred = {(row["case_id"], int(row["seq"])): row["pred_outcome"] for row in predictions}
    keys = [k for k in pred if k in truth]
    y_true = [truth[k] for k in keys]
    y_pred = [pred[k] for k in keys]
    acc = sum(t == p for t, p in zip(y_true, y_pred)) / len(keys) if keys else 0.0
    print(f"\n== {mode} ==")
    print(f"n={len(keys)} acc={acc:.3f} macroF1={macro_f1(y_true, y_pred, OUTCOMES):.3f}")
    print("truth", Counter(y_true), "pred", Counter(y_pred))


def load_pipeline(path: Path):
    spec = importlib.util.spec_from_file_location("student_pipeline", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"无法加载 pipeline: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ("predict_risk", "predict_outcome"):
        if not hasattr(module, name):
            raise SystemExit(f"pipeline 缺少 {name}(...)，无法做分离评测")
    return module


def as_outcome(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("pred_outcome", value.get("outcome", "")))
    return str(value)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", required=True, type=Path)
    parser.add_argument("--pipeline", type=Path)
    parser.add_argument("--risk", type=Path)
    parser.add_argument("--outcome", type=Path)
    args = parser.parse_args()

    risk_truth, outcome_truth, features = load_truth(args.answers)

    if args.pipeline:
        module = load_pipeline(args.pipeline)
        risk_predictions = []
        gold_outcomes = []
        end_to_end = []
        for key, feature in features.items():
            snapshot = module.predict_risk(feature)
            risk_predictions.append(snapshot)
            # Outcome-only uses teacher gold risk + the same context.
            gold = {
                "case_id": feature["case_id"],
                "seq": feature["seq"],
                "context": {
                    "stage": feature.get("stage_after"),
                    "cadence": feature.get("cadence", {}),
                },
                "risks": risk_truth[key],
            }
            gold_outcomes.append({
                "case_id": feature["case_id"],
                "seq": feature["seq"],
                "pred_outcome": as_outcome(module.predict_outcome(gold)),
            })
            # End-to-end uses the student's predicted risk as sole upstream input.
            end_to_end.append({
                "case_id": feature["case_id"],
                "seq": feature["seq"],
                "pred_outcome": as_outcome(module.predict_outcome(snapshot)),
            })
        risk_metrics(risk_truth, risk_predictions)
        outcome_metrics(outcome_truth, gold_outcomes, "Outcome-only (gold risk)")
        outcome_metrics(outcome_truth, end_to_end, "End-to-end (predicted risk)")
        return

    if args.risk:
        risk_metrics(risk_truth, read_jsonl(args.risk))
    if args.outcome:
        outcome_metrics(outcome_truth, read_csv(args.outcome), "Outcome (provided file)")


if __name__ == "__main__":
    main()
