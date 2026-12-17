# -*- coding: utf-8 -*-
"""数据层（PostgreSQL 交付包）要求的分析报告：``prediction_strategy.schema.json``。

数据层 ``database/visit_workflow.py`` 直接调用本模块：

    from agent_b.strategy_agent import generate_prediction_strategy_report
    report = generate_prediction_strategy_report(snapshot)

报告内容来自本项目的结局预测 + 策略推演（strategy_bundle_v2），只把结构压成
数据层契约，判定逻辑仍由 Agent B 自己负责：

    outcome        <- outcome.predict_outcome（与 v2 完全一致）
    primary_risk   <- bundle.main_risk + 快照中的 gaps
    other_risks    <- 按快照 status/level 推导 并行 / 监控 / 暂缓
    strategies     <- bundle.strategies，每条裁剪成八问字段
    strategy_source / anti_pattern_check / fact_guard <- 生成与质检元信息

数据层只依赖这份报告，不依赖 v2 bundle 的其他字段，因此这里做单向裁剪。
"""
from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from .integration.adapters import prepare_shared_snapshot, validate_shared_snapshot
from .outcome import predict_outcome, validate_outcome_output
from .strategy import generate_strategies_checked
from .strategy.validator import find_forbidden_phrases


@contextmanager
def _outcome_mode(mode: str | None):
    """临时设置 OUTCOME_MODE（结局模块从进程环境读取），结束后还原。"""
    if mode is None:
        yield
        return
    previous = os.environ.get("OUTCOME_MODE")
    os.environ["OUTCOME_MODE"] = mode
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("OUTCOME_MODE", None)
        else:
            os.environ["OUTCOME_MODE"] = previous

CATEGORIES = ("budget", "decision_chain", "competition", "timeline", "relationship")
CATEGORY_ZH = {
    "budget": "预算",
    "decision_chain": "决策链",
    "competition": "竞争",
    "timeline": "时间进度",
    "relationship": "客户关系",
}

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schema" / "prediction_strategy.schema.json"
)
VALIDATOR = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))

# 数据层报告里「其余风险」只允许这三种处置
DISPOSITIONS = ("并行", "监控", "暂缓")


def _join(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "；".join(str(item).strip() for item in value if str(item).strip())
    return str(value or "").strip()


def _text(value: Any, fallback: str) -> str:
    text = str(value or "").strip()
    return text or fallback


def _bigrams(text: str) -> set[str]:
    chars = re.findall(r"[一-鿿A-Za-z0-9]", text or "")
    return {chars[i] + chars[i + 1] for i in range(len(chars) - 1)}


def _similarity(left: dict, right: dict) -> float:
    a = _bigrams(left.get("title", "") + left.get("action_1_2w", ""))
    b = _bigrams(right.get("title", "") + right.get("action_1_2w", ""))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _strategy_card(strategy: dict, index: int) -> dict:
    """把 v2 的一条策略裁剪成数据层八问卡片。"""
    actions = strategy.get("actions") or []
    first = actions[0] if actions else {}
    name = _text(strategy.get("name"), f"策略 {index + 1}")
    when = _text(first.get("when"), "未来 1–2 周")
    what = _text(first.get("what"), name)
    sequence = _text(strategy.get("sequence_rationale"), what)
    return {
        "strategy_id": strategy.get("id") or ("A" if index == 0 else "B"),
        "title": name,
        "target_role": _text(first.get("who"), "客户决策相关角色"),
        "action_1_2w": f"{when}：{what}",
        "what_first": _text(first.get("why"), sequence),
        "which_path": f"走「{name}」路线：{_text(strategy.get('suitability'), '适用于当前主风险')}",
        "preconditions": _text(_join(strategy.get("prerequisites")), "客户愿意安排沟通"),
        "expected_gain": _text(
            _join((strategy.get("benefits") or []) + (strategy.get("benefit_metrics") or [])),
            "拿到可验证的推进结果",
        ),
        "cost": _text(_join(strategy.get("costs")), "需要投入协调时间"),
        "new_risks": _text(_join(strategy.get("new_risks")), "过度承诺"),
        "validation_signal": _text(strategy.get("verification"), "客户确认下一步"),
        "stop_loss": _text(strategy.get("stop_condition"), "连续两次无响应则降级投入"),
    }


def _dispositions(risks: dict, primary: str) -> dict[str, str]:
    """其余风险处置：present+高 → 并行；present/uncertain → 监控；其余 → 暂缓。"""
    out: dict[str, str] = {}
    for category in CATEGORIES:
        if category == primary:
            continue
        risk = risks.get(category) or {}
        status = risk.get("status", "absent")
        level = risk.get("level", "low")
        if status == "present" and level in ("high", "critical"):
            action = "并行"
        elif status in ("present", "uncertain"):
            action = "监控"
        else:
            action = "暂缓"
        out[CATEGORY_ZH[category]] = action
    return out


def _fact_guard(cards: list[dict]) -> list[str]:
    blob = json.dumps(cards, ensure_ascii=False)
    return [
        f"策略包含需核验的断言: {phrase}"
        for phrase in find_forbidden_phrases(blob)
    ]


def build_report(
    snapshot: dict,
    *,
    use_llm: bool | None = None,
    client: Any = None,
    cache: Any = None,
    outcome_mode: str | None = None,
) -> dict:
    """由 RiskSnapshot 生成数据层报告（不做外部 IO，便于测试）。

    ``outcome_mode`` 缺省时沿用环境变量 OUTCOME_MODE；都没给就走 ``rule``，
    与数据层 ``import_opportunities`` / ``history_api --outcome-mode`` 的默认值一致，
    这样没有模型密钥也能跑通落库。
    """
    shared = prepare_shared_snapshot(snapshot)
    validate_shared_snapshot(shared)

    mode = outcome_mode or os.getenv("OUTCOME_MODE", "rule").strip() or "rule"
    with _outcome_mode(mode):
        outcome = predict_outcome(shared)
    validate_outcome_output(outcome)

    if use_llm is None:
        use_llm = os.getenv("STRATEGY_USE_LLM", "0").strip().lower() not in ("0", "false", "no", "")

    strategy_result = generate_strategies_checked(shared, use_llm=use_llm, client=client, cache=cache)
    bundle = strategy_result["bundle"]
    main = bundle["main_risk"]
    category = main["category"]
    risk = shared["risks"][category]

    cards = [_strategy_card(item, index) for index, item in enumerate(bundle["strategies"])]
    while len(cards) < 2:  # v2 恒为两条；这里只做防御
        cards.append(dict(cards[-1], strategy_id="B" if cards[0]["strategy_id"] == "A" else "A"))

    similarity = _similarity(cards[0], cards[1])
    archetypes = [item.get("archetype") for item in bundle["strategies"]]
    # Structural difference matters more than wording: the two strategies must
    # differ in their first action or target role, not just in adjectives.
    first_actions = {card.get("action_1_2w") for card in cards}
    target_roles = {card.get("target_role") for card in cards}
    structurally_distinct = len(first_actions) == 2 or len(target_roles) == 2
    distinct = (
        similarity < 0.7
        and len({a for a in archetypes if a}) >= 2
        and structurally_distinct
    )
    violations = _fact_guard(cards)
    llm_meta = strategy_result.get("llm") or {}

    report = {
        "case_id": shared["case_id"],
        "seq": int(shared["seq"]),
        "stage": shared["context"]["stage"],
        "outcome": outcome,
        "primary_risk": {
            "category": category,
            "category_zh": CATEGORY_ZH[category],
            "status": main["status"],
            "level": main["level"],
            "evidence": list(main.get("evidence_refs") or []),
            "gaps": [gap for gap in (risk.get("gaps") or []) if str(gap).strip()],
        },
        "other_risks_disposition": _dispositions(shared["risks"], category),
        "strategies": cards,
        "strategy_source": "template+llm" if llm_meta.get("used") else "template",
        "anti_pattern_check": {
            "passed": distinct,
            "message": (
                f"两条策略原型 {'/'.join(str(a) for a in archetypes)} 不同，"
                f"首个动作/目标角色有差异，表述相似度 {similarity:.2f} < 0.70"
                if distinct
                else (
                    f"两条策略过于接近（相似度 {similarity:.2f}）、"
                    "原型重复或首个动作/目标角色无差异"
                )
            ),
        },
        "fact_guard": {"passed": not violations, "violations": violations},
    }
    validate_prediction_strategy_report(report)
    return report


def validate_prediction_strategy_report(report: dict) -> None:
    """出口门禁：schema + 恰好两条 + 实质不同 + 无禁用断言。"""
    VALIDATOR.validate(report)
    if len(report.get("strategies") or []) != 2:
        raise ValueError("必须输出恰好 2 条策略")
    if set(item.get("strategy_id") for item in report["strategies"]) != {"A", "B"}:
        raise ValueError("策略编号必须分别为 A 和 B")
    left, right = report["strategies"]
    if _similarity(left, right) >= 0.7:
        raise ValueError(f"两条策略表述高度雷同（相似度 {_similarity(left, right):.2f}）")
    if report["fact_guard"]["violations"]:
        raise ValueError(f"FactGuard 拦截到重大事实虚构: {report['fact_guard']['violations']}")


def generate_prediction_strategy_report(risk_snapshot: dict) -> dict:
    """数据层主入口：只读 RiskSnapshot，输出结局预测 + 双路径策略报告。"""
    return build_report(risk_snapshot)


def compare_scenarios(before_snapshot: dict, after_snapshot: dict) -> dict:
    """情境对照：改动前后各生成一份报告，并列出变化/未变的风险。"""
    before = generate_prediction_strategy_report(before_snapshot)
    after = generate_prediction_strategy_report(after_snapshot)
    if before["case_id"] != after["case_id"]:
        raise ValueError("情境对照必须属于同一商机")

    changed, unchanged = [], []
    for category in CATEGORIES:
        old = before_snapshot["risks"][category]
        new = after_snapshot["risks"][category]
        entry = {
            "category": category,
            "category_zh": CATEGORY_ZH[category],
            "before": {"status": old.get("status"), "level": old.get("level")},
            "after": {"status": new.get("status"), "level": new.get("level")},
        }
        (unchanged if old == new else changed).append(entry)

    return {
        "case_id": before["case_id"],
        "seq": before["seq"],
        "primary_risk_before": before["primary_risk"]["category_zh"],
        "primary_risk_after": after["primary_risk"]["category_zh"],
        "outcome_before": before["outcome"],
        "outcome_after": after["outcome"],
        "changed_risks": changed,
        "unchanged_risks": unchanged,
        "summary": (
            f"主风险 {before['primary_risk']['category_zh']} → {after['primary_risk']['category_zh']}；"
            f"结局 {before['outcome']['pred_outcome']} → {after['outcome']['pred_outcome']}；"
            f"未变化风险 {len(unchanged)} 项"
        ),
    }


__all__ = [
    "CATEGORY_ZH",
    "DISPOSITIONS",
    "build_report",
    "compare_scenarios",
    "generate_prediction_strategy_report",
    "validate_prediction_strategy_report",
]
