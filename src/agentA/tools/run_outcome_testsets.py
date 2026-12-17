# -*- coding: utf-8 -*-
"""跑 18 条金标测试集：打分器（rule） vs 打分参考+LLM终判（hybrid）。

  agentB\\agentb\\.venv\\Scripts\\python.exe agentA\\tools\\run_outcome_testsets.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))
from agent_b.outcome import predict_outcome  # noqa: E402

TESTSET = ROOT / "runs" / "outcome_testsets" / "testsets.jsonl"
RESULT = ROOT / "runs" / "outcome_testsets" / "results.json"


def load_key() -> str:
    """从环境变量读 key（不把任何本地路径写进仓库）。"""
    for name in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    raise RuntimeError("缺少 LLM_API_KEY / DEEPSEEK_API_KEY 环境变量")


def main() -> None:
    os.environ.setdefault("LLM_BASE_URL", "https://api.deepseek.com")
    os.environ.setdefault("LLM_MODEL", "deepseek-flash")
    os.environ["LLM_API_KEY"] = load_key()
    os.environ["OUTCOME_PROMPT_VARIANT"] = "distribution"
    os.environ["OUTCOME_ALLOW_RULE_FALLBACK"] = "0"

    tests = [json.loads(l) for l in TESTSET.read_text(encoding="utf-8").splitlines() if l.strip()]
    results = []
    for t in tests:
        snap = t["snapshot"]
        os.environ["OUTCOME_MODE"] = "rule"
        rule = predict_outcome(snap)
        os.environ["OUTCOME_MODE"] = "hybrid"
        try:
            hyb = predict_outcome(snap)
        except Exception as exc:  # noqa: BLE001
            hyb = {"pred_outcome": f"ERR:{type(exc).__name__}", "prob_win": None, "confidence": None}
        results.append({"test_id": t["test_id"], "gold": t["gold_outcome"],
                        "rule": rule, "hybrid": hyb})
        print(f"{t['test_id']:18s} 金标={t['gold_outcome']}  "
              f"规则={rule['pred_outcome']}({rule['prob_win']})  "
              f"hybrid={hyb.get('pred_outcome')}({hyb.get('prob_win')})  "
              f"LLM概率={hyb.get('outcome_probabilities')}")

    RESULT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    n = len(results)
    hit_rule = sum(1 for r in results if r["rule"]["pred_outcome"] == r["gold"])
    hit_hyb = sum(1 for r in results if r["hybrid"].get("pred_outcome") == r["gold"])
    print(f"\n规则命中 {hit_rule}/{n} = {hit_rule/n:.3f}；hybrid 命中 {hit_hyb}/{n} = {hit_hyb/n:.3f}")

    # 末帧单独统计（每个案例信息最完整的一帧）
    last = {}
    for r in results:
        case = r["test_id"].split("_seq")[0]
        last[case] = r  # 文件按 seq 升序，最后覆盖即末帧
    hit_last_rule = sum(1 for r in last.values() if r["rule"]["pred_outcome"] == r["gold"])
    hit_last_hyb = sum(1 for r in last.values() if r["hybrid"].get("pred_outcome") == r["gold"])
    print(f"末帧 6 案：规则 {hit_last_rule}/6，hybrid {hit_last_hyb}/6")
    print(f"明细 -> {RESULT}")


if __name__ == "__main__":
    main()
