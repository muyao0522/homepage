# -*- coding: utf-8 -*-
"""Agent B 抽样检查：取 Agent A 的真实 RiskSnapshot，看 B 的结局预测与策略输出。

用法：python tests/e2e/agent_b_sampling.py
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TRAIN = REPO / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
OUT = REPO / "runs" / "agentB_sampling"
AGENT_A = "http://127.0.0.1:8787"

sys.path.insert(0, str(REPO / "agentB" / "agentb" / "src"))
from agent_b.integration import run_agent_b  # noqa: E402

CATS = ("budget", "decision_chain", "competition", "timeline", "relationship")
ZH = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争", "timeline": "时间进度", "relationship": "客户关系"}
STATUS_ZH = {"present": "有风险", "uncertain": "待确认", "absent": "无风险"}

SAMPLES = [
    ("case_09", 5, "时间进度起点"),
    ("case_09", 10, "决策链起点"),
    ("case_09", 19, "竞争起点"),
    ("case_09", 28, "预算起点"),
    ("case_09", 57, "终局（四类风险并存）"),
    ("case_01", 75, "对照：金标赢单"),
]


def get_snapshot(case_id: str, seq: int) -> dict:
    url = f"{AGENT_A}/api/cases/{case_id}/snapshots?seq={seq}"
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def gold_for(case_id: str) -> dict:
    path = TRAIN / case_id
    risks = {}
    for line in (path / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            risks[int(row["seq"])] = row["risks"]
    outcomes = [
        json.loads(line) for line in (path / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    return {"risks": risks, "outcome": outcomes[-1]["final_outcome"], "frames": len(risks)}


def short(text, limit=60) -> str:
    text = str(text or "").replace("\n", " ").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def render(case_id: str, seq: int, label: str, snapshot: dict, result: dict, gold: dict) -> str:
    outcome = result["outcome"]
    bundle = result["strategy"]
    main = bundle["main_risk"]
    risks = snapshot["risks"]
    gold_risks = gold["risks"].get(seq, {})
    gold_present = [ZH[c] for c in CATS if (gold_risks.get(c) or {}).get("status") == "present"]

    lines = [f"## {case_id} / seq {seq} · {label}", ""]
    lines += ["### 输入（Agent A 快照）", "", "| 类别 | 状态 | 等级 | 证据 | claim |", "| --- | --- | --- | ---: | --- |"]
    for cat in CATS:
        risk = risks[cat]
        lines.append(
            f"| {ZH[cat]} | {STATUS_ZH.get(risk['status'], risk['status'])} | {risk['level']} | "
            f"{len(risk.get('evidence', []))} | {short(risk.get('claim'))} |"
        )
    lines.append("")

    lines += ["### 输出 1：结局预测", "",
              f"- 预测：**{outcome['pred_outcome']}**（p(赢单) = {outcome.get('prob_win')}，置信度 {outcome.get('confidence')}）",
              f"- 依据：{'；'.join(outcome.get('drivers', [])[:3])}",
              ""]

    lines += ["### 输出 2：策略（strategy_bundle_v2）", "",
              f"- 主风险：**{ZH[main['category']]}**（{main['status']}/{main['level']}，规则 {main['priority_rule']}）",
              f"- 判断：{main['reason']}",
              f"- 为什么是它：{short(main['why_main'], 90)}",
              ""]
    for strategy in bundle["strategies"]:
        first = strategy["actions"][0] if strategy["actions"] else {}
        lines.append(f"**策略 {strategy['id']}：{strategy['name']}**（原型 `{strategy['archetype']}`）")
        lines.append(f"- 首个动作：{first.get('when', '')} · {first.get('who', '')} → {first.get('what', '')}")
        lines.append(f"- 收益：{'；'.join(strategy['benefits'])}")
        lines.append(f"- 代价：{'；'.join(strategy['costs'])}")
        lines.append(f"- 验证信号：{strategy['verification']}")
        lines.append(f"- 止损：{strategy['stop_condition']}")
        lines.append("")

    comparison = bundle["comparison"]
    next_visit = bundle["next_visit"]
    lines += [
        f"- 推荐：策略 {comparison['recommendation']}；为什么不选另一条：{short(comparison['why_not_other'], 80)}",
        "",
        "### 输出 3：下一次拜访",
        "",
        f"- 目标：{next_visit['goal']}",
        f"- 时间 / 负责人：{next_visit['timing']} / {next_visit['owner']}",
        f"- 议程：{'；'.join(next_visit['agenda'][:2])}",
        f"- 要问：{'；'.join(next_visit['questions'][:3])}",
        "",
        "### 校验与金标对照",
        "",
        f"- 校验：outcome_ok = {result['validation']['outcome_ok']}，strategy_ok = {result['validation']['strategy_ok']}",
        f"- 事实边界：已知 {len(bundle['fact_boundary']['known'])} 条 / 假设 {len(bundle['fact_boundary']['assumptions'])} 条 / 未声称 {len(bundle['fact_boundary']['not_claimed'])} 条",
        f"- 金标结局：**{gold['outcome']}** → 预测{'一致 ✅' if outcome['pred_outcome'] == gold['outcome'] else '不一致 ❌'}",
        f"- 金标该帧风险：{('、'.join(gold_present)) or '无'}；B 的主风险是 {ZH[main['category']]}",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    blocks = []
    summary = []
    for case_id, seq, label in SAMPLES:
        snapshot = get_snapshot(case_id, seq)
        result = run_agent_b(snapshot, outcome_mode="rule")
        gold = gold_for(case_id)
        block = render(case_id, seq, label, snapshot, result, gold)
        blocks.append(block)
        (OUT / f"{case_id}_seq{seq:03d}.md").write_text(block, encoding="utf-8")
        summary.append({
            "case": case_id,
            "seq": seq,
            "label": label,
            "outcome": result["outcome"]["pred_outcome"],
            "prob_win": result["outcome"].get("prob_win"),
            "confidence": result["outcome"].get("confidence"),
            "main_risk": result["strategy"]["main_risk"]["category"],
            "strategies": [s["name"] for s in result["strategy"]["strategies"]],
            "gold": gold["outcome"],
        })
        print(f"{case_id}/seq{seq} {label}: 结局 {result['outcome']['pred_outcome']}"
              f"（{result['outcome'].get('prob_win')}）主风险 {ZH[result['strategy']['main_risk']['category']]}"
              f" | 金标 {gold['outcome']}")

    header = [
        "# Agent B 抽样检查（输入来自 Agent A 真实快照）",
        "",
        "| 样本 | 输入 | 预测结局 | p(赢单) | 主风险 | 金标结局 |",
        "| --- | --- | --- | ---: | --- | --- |",
    ]
    for item in summary:
        header.append(
            f"| {item['case']}/seq{item['seq']} | {item['label']} | {item['outcome']} | "
            f"{item['prob_win']} | {ZH[item['main_risk']]} | {item['gold']} |"
        )
    (OUT / "report.md").write_text("\n".join(header) + "\n\n" + "\n---\n\n".join(blocks), encoding="utf-8")
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告 -> {OUT / 'report.md'}")


if __name__ == "__main__":
    main()
