# -*- coding: utf-8 -*-
"""v4.2 开发评测：默认离线，仅显式选择模型模式才调用 API。"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path
from collections import Counter
from evaluate import OUTCOMES, load_truth, macro_f1
from agent_b.outcome_agent import LLMError, VERSION, _score_outcomes, predict_outcome

ROOT = Path(__file__).resolve().parent

def roc_auc_win(y_true_str: list[str], prob_win: list[float]) -> float | None:
    pairs = sorted(zip(prob_win, [1 if y == "赢单" else 0 for y in y_true_str]), key=lambda x: x[0])
    n_pos = sum(y for _, y in pairs)
    n_neg = len(pairs) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None
    rank_sum_pos, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        rank_sum_pos += sum(pairs[k][1] for k in range(i, j)) * avg_rank
        i = j
    return (rank_sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)



def metrics(rows: list[dict], prediction_key: str = "prediction") -> dict | None:
    """空集合没有成绩；没有赢/非赢两类时 AUC 未定义，用 null 表示。"""
    if not rows:
        return None
    truth = [r["truth"] for r in rows]
    pred = [r[prediction_key]["pred_outcome"] for r in rows]
    probs = [r[prediction_key]["prob_win"] for r in rows]
    auc = roc_auc_win(truth, probs)
    return {
        "n": len(rows),
        "acc": round(sum(t == p for t, p in zip(truth, pred)) / len(rows), 4),
        "macro_f1": round(macro_f1(truth, pred, OUTCOMES), 4),
        "auc_win": round(auc, 4) if auc is not None else None,
        "per_class_recall": {
            c: round(sum(t == c and p == c for t, p in zip(truth, pred)) / truth.count(c), 4)
            if c in truth else None for c in OUTCOMES
        },
    }


def summarize(rows: list[dict], mode: str, elapsed: float) -> dict:
    completed = [r for r in rows if r["prediction"] is not None]
    model_rows = [r for r in completed if r["prediction"]["source"] in ("hybrid_llm", "llm_only")]
    fallback_rows = [r for r in completed if r["prediction"]["source"] == "rule_fallback"]
    fixed = sum(r["scorer"]["pred_outcome"] != r["truth"] and
                r["prediction"]["pred_outcome"] == r["truth"] for r in model_rows)
    broken = sum(r["scorer"]["pred_outcome"] == r["truth"] and
                 r["prediction"]["pred_outcome"] != r["truth"] for r in model_rows)
    return {
        "mode": mode,
        "requested": len(rows),
        "completed": len(completed),
        "failed": len(rows) - len(completed),
        "model_success": len(model_rows),
        "model_coverage": len(model_rows) / len(rows) if rows else 0,
        "cached_results": sum(r["prediction"].get("llm_origin") == "cache" for r in model_rows),
        "successful_api_results": sum(r["prediction"].get("llm_origin") == "api" for r in model_rows),
        "api_attempts": sum(r.get("api_attempts", 0) for r in rows),
        "rule_fallbacks": len(fallback_rows),
        "failure_reasons": dict(Counter(r["failure_reason"] for r in rows if r.get("failure_reason"))),
        # 只有全部样本都有结果时，才给出全量系统成绩。
        "overall_system_metrics": metrics(completed) if len(completed) == len(rows) else None,
        "completed_subset_metrics": metrics(completed),
        # 下面两组严格使用相同的模型成功样本，避免样本选择偏差。
        "model_success_metrics": metrics(model_rows),
        "scorer_on_model_success_metrics": metrics(model_rows, "scorer"),
        "changed_vs_scorer": sum(r["prediction"]["pred_outcome"] != r["scorer"]["pred_outcome"] for r in model_rows),
        "fixed_vs_scorer": fixed,
        "broken_vs_scorer": broken,
        "net_correct_gain": fixed - broken,
        "elapsed_sec": round(elapsed, 2),
    }


def eval_mode(mode: str, items: list[dict], truth: list[str], output_file: Path) -> dict:
    old_mode = os.environ.get("OUTCOME_MODE")
    os.environ["OUTCOME_MODE"] = mode
    rows = []
    started = time.perf_counter()
    try:
        with output_file.open("w", encoding="utf-8") as fh:
            for index, (snapshot, label) in enumerate(zip(items, truth), 1):
                # 答案仅用于下面的评测记录，不传给 predict_outcome。
                row = {"case_id": snapshot["case_id"], "seq": snapshot["seq"],
                       "truth": label, "scorer": _score_outcomes(snapshot), "prediction": None}
                try:
                    result = predict_outcome(snapshot)
                    row.update(prediction=result, api_attempts=result.get("api_attempts", 0),
                               failure_reason=result.get("failure_reason"))
                except LLMError as exc:
                    row.update(failure_reason=exc.reason, api_attempts=exc.attempts)
                rows.append(row)
                fh.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                fh.flush()  # 中断仍保留已完成的记录，重跑可利用模型缓存。
                result = row["prediction"]
                status = result["source"] + ":" + result["pred_outcome"] if result else "FAILED:" + row["failure_reason"]
                print(f"[{mode} {index}/{len(items)}] {snapshot['case_id']}/{snapshot['seq']} {status}", flush=True)
    finally:
        if old_mode is None:
            os.environ.pop("OUTCOME_MODE", None)
        else:
            os.environ["OUTCOME_MODE"] = old_mode
    return summarize(rows, mode, time.perf_counter() - started)


def load_samples(sample: str):
    risk_truth, outcome_truth, features = load_truth(ROOT / "01_训练集")
    by_case = {}
    for key, feature in features.items():
        by_case.setdefault(feature["case_id"], []).append(key)
    selected = []
    for keys in by_case.values():
        keys.sort(key=lambda k: int(features[k]["seq"]))
        if sample == "all":
            selected.extend(keys)
        elif sample == "last":
            selected.append(keys[-1])
        else:
            selected.extend(keys[i] for i in sorted({0, len(keys) // 2, len(keys) - 1}))
    selected.sort(key=lambda k: (features[k]["case_id"], int(features[k]["seq"])))
    items, truth = [], []
    for key in selected:
        f = features[key]
        items.append({"case_id": f["case_id"], "seq": int(f["seq"]),
                      "context": {"stage": f.get("stage_after"), "cadence": f.get("cadence", {})},
                      "risks": risk_truth[key]})
        truth.append(outcome_truth[key])
    return items, truth


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", choices=("landmarks", "last", "all"), default="landmarks",
                        help="landmarks: 每商机首/中/末；last: 仅末事件；all: 全部训练事件")
    parser.add_argument("--modes", nargs="+", choices=("rule", "hybrid", "llm_only"))
    parser.add_argument("--with-llm", action="store_true", help="兼容开关：运行 rule/hybrid/llm_only")
    parser.add_argument("--allow-rule-fallback", action="store_true", help="显式允许应急打分回退，并单独统计")
    parser.add_argument("--prompt-variant", choices=("baseline", "evidence-aware", "distribution"), default="distribution",
                        help="对照原提示词与证据使用原则；样本与权重不变")
    args = parser.parse_args()
    if args.modes and args.with_llm:
        parser.error("--modes 与 --with-llm 二选一")
    modes = args.modes or (["rule", "hybrid", "llm_only"] if args.with_llm else ["rule"])
    modes = list(dict.fromkeys(modes))
    if any(m != "rule" for m in modes) and not os.getenv("LLM_API_KEY", "").strip():
        parser.error("缺少 LLM_API_KEY；本轮未发起请求，不用规则成绩冒充模型结果")
    os.environ["OUTCOME_ALLOW_RULE_FALLBACK"] = "1" if args.allow_rule_fallback else "0"
    os.environ["OUTCOME_PROMPT_VARIANT"] = args.prompt_variant
    items, truth = load_samples(args.sample)
    run_dir = ROOT / "outputs" / ("v42_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    run_dir.mkdir(parents=True, exist_ok=False)
    report = {"version": VERSION, "scope": "training_gold_risk_development", "sample": args.sample,
              "prompt_variant": args.prompt_variant,
              "n": len(items), "model": os.getenv("LLM_MODEL", "deepseek-flash"), "temperature": 0,
              "allow_rule_fallback": args.allow_rule_fallback,
              "predictor_sha256": hashlib.sha256((ROOT / "agent_b" / "outcome_agent.py").read_bytes()).hexdigest(),
              "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "results": []}
    print(f"每模式 {len(items)} 条；模型模式 {sum(m != 'rule' for m in modes)} 个；每条最多尝试3次，命中缓存则不请求。", flush=True)
    print(f"结果目录：{run_dir}", flush=True)
    for mode in modes:
        result = eval_mode(mode, items, truth, run_dir / (mode + ".jsonl"))
        report["results"].append(result)
        (run_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return 2 if any(r["failed"] for r in report["results"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
