# -*- coding: utf-8 -*-
"""Render a StrategyBundle as a human-readable markdown card."""
from __future__ import annotations

from .main_risk import BAND_LABELS, RULE_LABELS


def _cell(value) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "／").replace("\n", " ").strip()


def _bullets(items, empty: str = "无") -> list[str]:
    if not items:
        return [f"- {empty}"]
    return [f"- {item}" for item in items]


def _render_strategy(strategy: dict) -> list[str]:
    lines = [
        f"## 策略 {strategy['id']}：{strategy['name']}",
        "",
        f"- 原型：`{strategy['archetype']}`",
        f"- 目标风险：{strategy['target_risk']}",
        f"- 适用场景：{strategy['suitability']}",
        f"- 行动顺序：{strategy.get('sequence_rationale', '')}",
        "",
        "### 行动",
        "",
        "| 时间 | 角色 | 动作 | 产出 | 依据 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for action in strategy["actions"]:
        basis = action.get("basis") or {}
        if basis.get("type") == "evidence":
            basis_text = f"seq {basis.get('seq')}"
        elif basis.get("type") == "gap":
            basis_text = f"缺口：{basis.get('gap')}"
        else:
            basis_text = ""
        lines.append(
            "| {when} | {who} | {what} | {output} | {basis} |".format(
                when=_cell(action["when"]),
                who=_cell(action["who"]),
                what=_cell(action["what"]),
                output=_cell(action["output"]),
                basis=_cell(basis_text),
            )
        )
    lines += ["", "### 为什么现在做", ""]
    for index, action in enumerate(strategy["actions"], start=1):
        lines.append(f"- 动作 {index}：{action.get('why', '')}")
    lines += [
        "",
        "### 适用条件",
        *_bullets(strategy["prerequisites"]),
        "",
        "### 收益",
        *_bullets(strategy["benefits"]),
        "",
        "### 可验证收益",
        *_bullets(strategy.get("benefit_metrics")),
        "",
        "### 代价",
        *_bullets(strategy["costs"]),
        "",
        "### 代价拆解",
        "",
        "| 类型 | 内容 |",
        "| --- | --- |",
    ]
    breakdown = strategy.get("cost_breakdown") or {}
    for label, key in (
        ("时间", "time"),
        ("资源", "resource"),
        ("关系", "relationship"),
        ("机会成本", "opportunity_cost"),
    ):
        lines.append(f"| {label} | {_cell(breakdown.get(key))} |")
    lines += [
        "",
        "### 可能引入的新风险",
        *_bullets(strategy["new_risks"]),
        "",
        f"- 验证信号：{strategy['verification']}",
        f"- 止损条件：{strategy['stop_condition']}",
        "",
    ]
    return lines


def render_card(bundle: dict) -> str:
    """Render a StrategyBundle as a markdown strategy card."""
    main = bundle["main_risk"]
    lines = [
        f"# 策略卡：{bundle['case_id']} · seq {bundle['seq']}",
        "",
        f"- 模式：`{bundle['mode']}`",
        "",
        "## 主风险",
        "",
        f"- 类别：{main['category']}",
        f"- 状态：{main['status']}",
        f"- 等级：{main['level']}",
        f"- 优先级带：{BAND_LABELS.get(main.get('priority_band'), main.get('priority_band', '-'))}",
        f"- 判定规则：{RULE_LABELS.get(main.get('priority_rule'), main.get('priority_rule', '-'))}",
        f"- 判断：{main['reason']}",
        f"- 为什么是主风险：{main['why_main']}",
    ]
    if main.get("runner_up"):
        runner = main["runner_up"]
        lines.append(
            f"- 次优风险：{runner['category']}"
            f"（{runner['status']}/{runner['level']}，"
            f"{BAND_LABELS.get(runner.get('priority_band'), runner.get('priority_band', '-'))}）"
        )
        if main.get("tie"):
            lines.append(
                "- 注意：主风险和次优风险在同一优先级带，"
                "先按业务规则处理主风险，同时并行确认次优风险。"
            )
    lines += [
        f"- 为什么不是次优风险：{main.get('why_not_runner_up', '')}",
        "",
        "## 证据",
        "",
    ]
    if main.get("evidence_refs"):
        for ref in main["evidence_refs"]:
            lines.append(f"- seq {ref['seq']}：「{ref['quote']}」")
    else:
        lines.append("- 无直接证据（信息不足或主风险为 uncertain）")
    lines += ["", "## 并行风险", ""]
    if bundle.get("secondary_risks"):
        lines += ["| 类别 | 状态 | 等级 | 动作 |", "|---|---|---|---|"]
        for risk in bundle["secondary_risks"]:
            lines.append(
                f"| {_cell(risk['category'])} | {_cell(risk['status'])} | "
                f"{_cell(risk['level'])} | {_cell(risk['action'])} |"
            )
    else:
        lines.append("- 无")
    lines.append("")

    next_visit = bundle.get("next_visit") or {}
    if next_visit:
        lines += [
            "## 下一次拜访计划",
            "",
            f"- 目标：{next_visit.get('goal', '')}",
            f"- 建议策略：{next_visit.get('strategy_id', '')}",
            f"- 时间：{next_visit.get('timing', '')}",
            f"- 负责人：{next_visit.get('owner', '')}",
            "",
            "### 议程",
            *_bullets(next_visit.get("agenda")),
            "",
            "### 要问的问题",
            *_bullets(next_visit.get("questions")),
            "",
            "### 期望产出",
            *_bullets(next_visit.get("desired_outputs")),
            "",
        ]
        follow_ups = next_visit.get("follow_ups") or []
        if follow_ups:
            lines += [
                "### 后续动作",
                "",
                "| 时间 | 动作 | 产出 |",
                "| --- | --- | --- |",
            ]
            for item in follow_ups:
                lines.append(
                    f"| {_cell(item.get('when'))} | {_cell(item.get('what'))} | "
                    f"{_cell(item.get('output'))} |"
                )
            lines.append("")
        lines += [
            f"- 成功信号：{next_visit.get('success_signal', '')}",
            "",
        ]

    for strategy in bundle["strategies"]:
        lines += _render_strategy(strategy)

    comparison = bundle["comparison"]
    lines += [
        "## 比较与推荐",
        "",
        f"- 比较维度：{'、'.join(comparison['dimensions'])}",
        "",
    ]
    matrix = comparison.get("matrix") or []
    if matrix:
        lines += [
            "| 维度 | A | B |",
            "| --- | --- | --- |",
        ]
        for row in matrix:
            lines.append(
                f"| {_cell(row.get('dimension'))} | {_cell(row.get('A'))} | "
                f"{_cell(row.get('B'))} |"
            )
        lines.append("")
    lines += [
        f"- 推荐：策略 {comparison['recommendation']}",
        f"- 推荐理由：{comparison.get('recommendation_reason', '')}",
        f"- 为什么不选另一条：{comparison['why_not_other']}",
        "",
        "### 什么条件下换另一条",
        "",
        *_bullets(comparison.get("switch_conditions")),
        "",
        "## 待确认",
        "",
        *_bullets(bundle.get("pending_questions")),
        "",
        "## 事实边界",
        "",
        "### 已知",
        *_bullets(bundle["fact_boundary"].get("known")),
        "",
        "### 假设",
        *_bullets(bundle["fact_boundary"].get("assumptions")),
        "",
        "### 未声称",
        *_bullets(bundle["fact_boundary"].get("not_claimed")),
        "",
    ]
    return "\n".join(lines).rstrip() + "\n"
