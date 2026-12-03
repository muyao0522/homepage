# -*- coding: utf-8 -*-
"""一键运行三组对比实验（rule / hybrid / llm_only），输出 T5 对比实验表。

用法：
    python run_ablation.py
"""
from __future__ import annotations

import json
import os
import time

from pathlib import Path

from evaluate import OUTCOMES, load_truth, macro_f1
from outcome_agent import predict_outcome


def roc_auc_win(y_true_str: list[str], prob_win: list[float]) -> float:
    pairs = sorted(zip(prob_win, [1 if y == "赢单" else 0 for y in y_true_str]), key=lambda x: x[0])
    n_pos = sum(y for _, y in pairs)
    n_neg = len(pairs) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.0
    rank_sum_pos, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        rank_sum_pos += sum(pairs[k][1] for k in range(i, j)) * avg_rank
        i = j
    return (rank_sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def eval_mode(mode: str, items: list[dict], y_true: list[str]) -> dict:
    os.environ["OUTCOME_MODE"] = mode
    t0 = time.perf_counter()
    y_pred, prob_win = [], []
    llm_hits = 0

    print(f"\n>>> 开始运行模式: {mode} (共 {len(items)} 条)...")
    for idx, snap in enumerate(items, 1):
        res = predict_outcome(snap)
        y_pred.append(res["pred_outcome"])
        prob_win.append(float(res.get("prob_win", 0.5)))
        if res.get("source") in ("hybrid_llm", "llm_only"):
            llm_hits += 1
        if idx % 60 == 0 or idx == len(items):
            print(f"    [{mode}] 进度 {idx}/{len(items)} (已触发LLM: {llm_hits} 条, 耗时 {time.perf_counter()-t0:.1f}s)")

    elapsed = time.perf_counter() - t0
    acc = sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true)
    mf1 = macro_f1(y_true, y_pred, OUTCOMES)
    auc = roc_auc_win(y_true, prob_win)

    last_by_case = {}
    for row, t, p in zip(items, y_true, y_pred):
        cid, seq = row["case_id"], row["seq"]
        if cid not in last_by_case or seq > last_by_case[cid][0]:
            last_by_case[cid] = (seq, t, p)
    last_hit = sum(1 for _, t, p in last_by_case.values() if t == p)

    per_class_recall = {}
    for c in OUTCOMES:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == c and p == c)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == c and p != c)
        per_class_recall[c] = round(tp / (tp + fn), 3) if (tp + fn) else 0.0

    return {
        "mode": mode,
        "acc": round(acc, 3),
        "macro_f1": round(mf1, 3),
        "auc_win": round(auc, 3),
        "last_hit": f"{last_hit}/{len(last_by_case)}",
        "llm_hits": llm_hits,
        "elapsed_sec": round(elapsed, 2),
        "per_class_recall": per_class_recall,
    }


def main() -> None:
    risk_truth, outcome_truth, features = load_truth(Path("01_训练集"))
    items, y_true = [], []
    for key in sorted(features.keys()):
        f = features[key]
        items.append({
            "case_id": f["case_id"],
            "seq": int(f["seq"]),
            "context": {"stage": f.get("stage_after"), "cadence": f.get("cadence", {})},
            "risks": risk_truth[key],
        })
        y_true.append(outcome_truth[key])

    has_key = bool(os.getenv("LLM_API_KEY", "").strip())
    print(f"检测到 LLM_API_KEY: {'已配置' if has_key else '未配置（hybrid/llm_only 将自动降级为 rule）'}")
    print(f"当前模型: {os.getenv('LLM_MODEL', '未设置')} | Base URL: {os.getenv('LLM_BASE_URL', '未设置')}")

    results = [eval_mode(m, items, y_true) for m in ("rule", "hybrid", "llm_only")]

    print("\n================ T5 对比实验汇总表（Outcome-only / 金标风险） ================")
    print("| 模式 | Acc | macro-F1 | 赢单 AUC | 末事件 | LLM生效条数 | 耗时(s) | 五类 Recall (赢/丢/滞/暂/延) |")
    print("|---|---:|---:|---:|---:|---:|---:|---|")
    for r in results:
        rc = r["per_class_recall"]
        rc_str = f"{rc['赢单']}/{rc['丢单']}/{rc['停滞']}/{rc['暂停']}/{rc['延期']}"
        print(
            f"| {r['mode']:8s} | {r['acc']:.3f} | {r['macro_f1']:.3f} | {r['auc_win']:.3f} "
            f"| {r['last_hit']} | {r['llm_hits']:4d} | {r['elapsed_sec']:6.2f} | {rc_str} |"
        )

    Path("ablation_report.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n已保存详细结果到 ablation_report.json")


if __name__ == "__main__":
    main()