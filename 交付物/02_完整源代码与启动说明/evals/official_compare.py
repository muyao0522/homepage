# -*- coding: utf-8 -*-
"""用老师官方 evaluate.py 的同一套口径复核我们的指标。"""
from __future__ import annotations

import csv
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2"
TRAIN = PKG / "01_训练集"
RUNS = ROOT / "runs" / "current"
OUT = ROOT / "runs" / "official_check"
OUT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT / "src" / "agentB" / "agentb" / "src"))
os.environ.setdefault("OUTCOME_MODE", "rule")
from agent_b.outcome import predict_outcome  # noqa: E402

spec = importlib.util.spec_from_file_location("official_evaluate", PKG / "evaluate.py")
official = importlib.util.module_from_spec(spec)
spec.loader.exec_module(official)

cases = sorted(path.name for path in TRAIN.glob("case_*"))
snapshots = []
features = {}
gold = {}
for case in cases:
    rows = [
        json.loads(line)
        for line in (RUNS / f"{case}.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    snapshots.extend(rows)
    for line in (TRAIN / case / "features.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            features[(case, int(row["seq"]))] = row
    for line in (TRAIN / case / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            gold[(case, int(row["seq"]))] = row["risks"]

# 1) 我们的预测文件
risk_path = OUT / "risk_predictions.jsonl"
risk_path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in snapshots), encoding="utf-8")
outcome_path = OUT / "outcome_predictions.csv"
with outcome_path.open("w", encoding="utf-8", newline="") as handle:
    writer = csv.writer(handle)
    writer.writerow(["case_id", "seq", "pred_outcome", "prob_win"])
    for row in snapshots:
        result = predict_outcome(row)
        writer.writerow([row["case_id"], row["seq"], result["pred_outcome"], result["prob_win"]])

print("=== 官方 evaluate.py 输出（预测风险 + 预测结局）===")
proc = subprocess.run(
    [
        sys.executable,
        str(PKG / "evaluate.py"),
        "--answers",
        str(TRAIN),
        "--risk",
        str(risk_path),
        "--outcome",
        str(outcome_path),
    ],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
print(proc.stdout)
print(proc.stderr[-800:] if proc.stderr else "")

# 2) 官方口径的结局 macroF1
truth = {(row["case_id"], int(row["seq"])): row["final_outcome"] for row in
         (json.loads(line) for path in TRAIN.glob("case_*/outcome_labels.jsonl")
          for line in path.read_text(encoding="utf-8").splitlines() if line.strip())}
y_true = []
y_pred = []
for row in snapshots:
    key = (row["case_id"], int(row["seq"]))
    if key in truth:
        y_true.append(truth[key])
        y_pred.append(predict_outcome(row)["pred_outcome"])
print(f"End-to-end 官方口径: acc={sum(a==b for a,b in zip(y_true,y_pred))/len(y_true):.3f} "
      f"macroF1={official.macro_f1(y_true, y_pred, official.OUTCOMES):.3f} n={len(y_true)}")

# 3) 金标风险输入下的结局（Outcome-only）
gold_true = []
gold_pred = []
gold_skipped = 0
for (case, seq), risks in sorted(gold.items()):
    feature = features.get((case, seq))
    if feature is None:
        continue
    snapshot = {
        "case_id": case,
        "seq": seq,
        "context": {"stage": feature.get("stage_after"), "cadence": feature.get("cadence", {})},
        "risks": risks,
    }
    try:
        result = predict_outcome(snapshot)
    except Exception:
        gold_skipped += 1
        continue
    gold_true.append(truth[(case, seq)])
    gold_pred.append(result["pred_outcome"])
print(f"Outcome-only（金标风险）: acc={sum(a==b for a,b in zip(gold_true,gold_pred))/len(gold_true):.3f} "
      f"macroF1={official.macro_f1(gold_true, gold_pred, official.OUTCOMES):.3f} "
      f"n={len(gold_true)} skipped={gold_skipped}")
