# -*- coding: utf-8 -*-
"""结局预测对比：金标 vs 打分器(rule) vs 大模型(llm_only)。

用 agentB 的 venv 运行（需要 jsonschema）：
  agentB\\agentb\\.venv\\Scripts\\python.exe agentA\\tools\\compare_outcome.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # sale_agent/
sys.path.insert(0, str(ROOT / "agentA" / "kernel"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))

import risk_judge  # noqa: E402
from agent_b.outcome import predict_outcome  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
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
    """与生产一致：预算/决策链的 absent -> uncertain，并共用等级。"""
    for s in snaps:
        risks = s["risks"]
        shared = next((v["level"] for v in risks.values() if v["status"] == "present"), "medium")
        for cat in ("budget", "decision_chain"):
            if risks[cat]["status"] == "absent":
                risks[cat]["status"] = "uncertain"
                risks[cat]["level"] = shared
    return snaps


def main() -> None:
    os.environ.setdefault("LLM_BASE_URL", "https://api.deepseek.com")
    os.environ.setdefault("LLM_MODEL", "deepseek-flash")
    os.environ["LLM_API_KEY"] = load_key()
    os.environ["OUTCOME_PROMPT_VARIANT"] = "distribution"
    os.environ["OUTCOME_ALLOW_RULE_FALLBACK"] = "0"

    rows = []
    for case_dir in sorted(DATA.glob("case_*")):
        gold_rows = [json.loads(l) for l in (case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        gold = gold_rows[0]["final_outcome"]
        snaps = normalize(risk_judge.judge_file(case_dir))
        picks = [len(snaps) // 2, len(snaps) - 1]          # 中段 + 末帧
        for idx in picks:
            snap = snaps[idx]
            os.environ["OUTCOME_MODE"] = "rule"
            try:
                r = predict_outcome(snap)
            except Exception as exc:
                r = {"pred_outcome": f"ERR:{type(exc).__name__}", "prob_win": None, "confidence": None}
            os.environ["OUTCOME_MODE"] = "llm_only"
            try:
                l = predict_outcome(snap)
            except Exception as exc:
                l = {"pred_outcome": f"ERR:{type(exc).__name__}", "prob_win": None, "confidence": None}
            rows.append({
                "case": snap["case_id"], "seq": snap["seq"], "gold": gold,
                "rule": r.get("pred_outcome"), "rule_prob": r.get("prob_win"), "rule_conf": r.get("confidence"),
                "rule_top2": r.get("top2_candidates"), "rule_scores": r.get("score_breakdown"),
                "llm": l.get("pred_outcome"), "llm_prob": l.get("prob_win"), "llm_conf": l.get("confidence"),
            })
            print(f"{snap['case_id']} seq{snap['seq']:>3} 金标={gold}  规则={r.get('pred_outcome')}({r.get('prob_win')})  "
                  f"LLM={l.get('pred_outcome')}({l.get('prob_win')})")

    out = ROOT / "runs" / "outcome_compare.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    hit_rule = sum(1 for x in rows if x["rule"] == x["gold"])
    hit_llm = sum(1 for x in rows if x["llm"] == x["gold"])
    print(f"\n规则命中 {hit_rule}/{len(rows)}，LLM 命中 {hit_llm}/{len(rows)}")
    print(f"明细 -> {out}")


if __name__ == "__main__":
    main()
