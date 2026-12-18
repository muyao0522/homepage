# -*- coding: utf-8 -*-
"""策略合理性 / 幻觉率评测。

默认只跑规则模板（快）；加 --llm 会用共享模型配置跑 LLM 改写并统计 claim 支持率。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "agentB" / "agentb" / "src"))

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
RUNS = ROOT / "runs" / "current"


def last_snapshot(case: str) -> dict:
    lines = [line for line in (RUNS / f"{case}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return json.loads(lines[-1])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true")
    args = parser.parse_args()

    if args.llm:
        cfg = json.loads((ROOT / "runtime" / "model_config.json").read_text(encoding="utf-8"))
        os.environ.setdefault("LLM_API_KEY", cfg.get("apiKey", ""))
        os.environ.setdefault("LLM_BASE_URL", cfg.get("baseUrl", "https://api.deepseek.com"))
        os.environ.setdefault("LLM_MODEL", cfg.get("model", "deepseek-chat"))

    from agent_b.integration import run_agent_b
    from agent_b.strategy.llm import client_from_env

    client = client_from_env() if args.llm else None
    rows = []
    for case_dir in sorted(DATA.glob("case_*")):
        case = case_dir.name
        snap = last_snapshot(case)
        result = run_agent_b(snap, use_llm=args.llm, client=client, outcome_mode="rule")
        strategy = result.get("strategy") or {}
        validation = result.get("validation") or {}
        main = strategy.get("main_risk") or {}
        meta = result.get("meta") or {}
        llm_meta = (meta.get("strategy_llm") or {}) if args.llm else {}
        claim = (llm_meta.get("claim_audit") or {}) if args.llm else {}
        semantic = (claim.get("semantic") or {}) if args.llm else {}
        total_claims = int(claim.get("total") or 0)
        supported = int(claim.get("supported") or 0)
        verifiable = int(claim.get("verifiable_claims") or 0)
        semantic_total = int(semantic.get("total") or 0)
        semantic_supported = int(semantic.get("supported") or 0)
        boundary = strategy.get("fact_boundary") or {}
        known = [str(item) for item in (boundary.get("known") or [])]
        snapshot_text = json.dumps(snap.get("risks") or {}, ensure_ascii=False)
        quote_known = [item for item in known if item.startswith("seq ")]
        grounded = 0
        for item in quote_known:
            if ":" not in item:
                continue
            quote = item.split(":", 1)[1].strip()
            if quote and quote in snapshot_text:
                grounded += 1
        rows.append(
            {
                "case": case,
                "strategy_ok": bool(validation.get("strategy_ok")),
                "strategies": len(strategy.get("strategies") or []),
                "main_evidence": len(main.get("evidence_refs") or []),
                "pending": len(strategy.get("pending_questions") or []),
                "gaps": len((snap.get("risks", {}).get(main.get("category", ""), {}) or {}).get("gaps") or []),
                "known": len(quote_known),
                "grounded": grounded,
                "llm_requested": bool(llm_meta.get("requested")),
                "llm_used": bool(llm_meta.get("used")),
                "fallback": bool(llm_meta.get("fallback")),
                "claims": total_claims,
                "claims_supported": supported,
                "verifiable": verifiable,
                "semantic_total": semantic_total,
                "semantic_supported": semantic_supported,
            }
        )

    print(f"{'case':10s} {'策略通过':>6s} {'策略数':>4s} {'主风险证据':>6s} {'缺口覆盖':>8s}")
    for row in rows:
        cover = f"{row['pending']}/{row['gaps']}" if row["gaps"] else "-"
        print(
            f"{row['case']:10s} {str(row['strategy_ok']):>6s} {row['strategies']:>4d}"
            f" {row['main_evidence']:>6d} {cover:>8s}"
        )

    passed = sum(1 for row in rows if row["strategy_ok"] and row["strategies"] == 2)
    print(f"\n策略生成通过率: {passed}/{len(rows)}")
    print(f"主风险证据覆盖率: {sum(1 for row in rows if row['main_evidence'] > 0)}/{len(rows)}")
    known_total = sum(row["known"] for row in rows)
    grounded = sum(row["grounded"] for row in rows)
    if known_total:
        print(f"fact_boundary 已知事实有据率: {grounded/known_total:.3f} ({grounded}/{known_total})")

    if args.llm:
        total = sum(row["claims"] for row in rows)
        supported = sum(row["claims_supported"] for row in rows)
        semantic_total = sum(row["semantic_total"] for row in rows)
        semantic_supported = sum(row["semantic_supported"] for row in rows)
        fallbacks = sum(1 for row in rows if row["fallback"])
        print(f"LLM 改写使用率: {sum(1 for row in rows if row['llm_used'])}/{len(rows)}")
        print(f"模板回退率: {fallbacks}/{len(rows)}")
        if total:
            print(f"claim 支持率: {supported/total:.3f} ({supported}/{total})")
            print(f"claim 幻觉率: {1 - supported/total:.3f}")
        if semantic_total:
            print(f"语义校验支持率: {semantic_supported/semantic_total:.3f}")
            print(f"语义校验幻觉率: {1 - semantic_supported/semantic_total:.3f}")


if __name__ == "__main__":
    main()
