# -*- coding: utf-8 -*-
"""case_09 单帧：打分器（rule） vs 打分参考 + LLM 终判（hybrid）。

  agentB\\agentb\\.venv\\Scripts\\python.exe agentA\\tools\\compare_outcome_case09.py [seq]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentA" / "kernel"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))

import risk_judge  # noqa: E402
from agent_b.outcome import predict_outcome  # noqa: E402

CASE = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集" / "case_09"
CN = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争",
      "timeline": "时间进度", "relationship": "客户关系"}


def load_key() -> str:
    """从环境变量读 key（不把任何本地路径写进仓库）。"""
    for name in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    raise RuntimeError("缺少 LLM_API_KEY / DEEPSEEK_API_KEY 环境变量")


def normalize(snaps):
    for s in snaps:
        risks = s["risks"]
        shared = next((v["level"] for v in risks.values() if v["status"] == "present"), "medium")
        for cat in ("budget", "decision_chain"):
            if risks[cat]["status"] == "absent":
                risks[cat]["status"] = "uncertain"
                risks[cat]["level"] = shared
    return snaps


def show(tag: str, snap: dict, res: dict) -> None:
    print(f"\n--- {tag} ---")
    print(f"预测={res.get('pred_outcome')}  prob_win={res.get('prob_win')}  confidence={res.get('confidence')}  "
          f"source={res.get('source')}")
    scores = res.get("score_breakdown") or {}
    if scores:
        print("分数：" + "  ".join(f"{k}={v}" for k, v in scores.items()))
    if res.get("top2_candidates"):
        print(f"top2={res['top2_candidates']}  margin={res.get('score_margin')}")
    if res.get("outcome_probabilities"):
        print("LLM 概率：" + "  ".join(f"{k}={v}" for k, v in res["outcome_probabilities"].items()))
    if res.get("llm_origin"):
        print(f"LLM 来源={res['llm_origin']}  尝试={res.get('api_attempts')}")
    print(f"drivers={res.get('drivers')}")


def main() -> None:
    seq = int(sys.argv[1]) if len(sys.argv) > 1 else 57
    os.environ.setdefault("LLM_BASE_URL", "https://api.deepseek.com")
    os.environ.setdefault("LLM_MODEL", "deepseek-flash")
    os.environ["LLM_API_KEY"] = load_key()
    os.environ["OUTCOME_PROMPT_VARIANT"] = "distribution"
    os.environ["OUTCOME_ALLOW_RULE_FALLBACK"] = "0"

    snaps = normalize(risk_judge.judge_file(CASE))
    snap = next(s for s in snaps if int(s["seq"]) == seq)

    gold = json.loads((CASE / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0])["final_outcome"]
    print(f"输入：{snap['case_id']} seq={snap['seq']}  阶段={snap['context']['stage']}  "
          f"cadence={snap['context']['cadence']}")
    for cat in CN:
        r = snap["risks"][cat]
        ev = r.get("evidence") or []
        print(f"  {CN[cat]:5s} status={r['status']:9s} level={r['level']:8s} 证据={len(ev)}条"
              + (f"  首句={ev[0]['quote'][:28]}" if ev else ""))
    print(f"\n金标结局：{gold}")

    os.environ["OUTCOME_MODE"] = "rule"
    rule = predict_outcome(snap)
    show("打分器（rule）", snap, rule)

    os.environ["OUTCOME_MODE"] = "hybrid"
    try:
        hyb = predict_outcome(snap)
        show("打分参考 + LLM 终判（hybrid）", snap, hyb)
    except Exception as exc:
        print(f"\n--- hybrid ---\n调用失败：{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
