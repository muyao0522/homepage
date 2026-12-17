# -*- coding: utf-8 -*-
"""对话自建商机的逐帧 LLM 判定（增量）。

与 `judge_case` 的区别：
- 只对「本次这条拜访的候选类」调用模型，非候选类沿用上一帧状态；
- 每案维护自己的历史输出与上一帧状态，避免每来一条就重判整案；
- 失败由调用方回退到盲判，不阻塞对话。
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Set

from src.risk_core import agent_judge as aj

CATEGORIES = aj.CATEGORIES
_LOCK = threading.Lock()


class _State:
    def __init__(self) -> None:
        self.key, self.base, self.model = aj.resolve_config()
        self.calls = 0
        self.comp_onset: int | None = None


_STATES: Dict[str, _State] = {}


def _state(case_id: str) -> _State:
    state = _STATES.get(case_id)
    if state is None:
        state = _State()
        _STATES[case_id] = state
    return state


def candidates_for_frame(row: dict) -> Set[str]:
    """hybrid：核心两类始终判 + 路由候选；full：五类；router：只判候选。"""
    mode = aj.candidate_mode()
    if mode == "full":
        return set(CATEGORIES)
    categories: Set[str] = set()
    for index, change in enumerate(row.get("changes", [])):
        result = aj.risk_router.route_change(
            int(row["seq"]),
            index,
            str(change.get("field") or ""),
            str(change.get("evidence") or ""),
            str(change.get("new") or ""),
        )
        categories.update(result.risk_types())
    if mode == "hybrid":
        categories.update(aj.HYBRID_CORE)
    return categories


def judge_frame_llm(case_id: str, rows: List[dict], index: int, prev_risks: Dict[str, Any]) -> Dict[str, Any]:
    """判定 rows[index] 这一帧；非候选类沿用上一帧（present 才结转）。

    每帧独立判定：不带此前模型输出，避免模型被自己早先的「无」锚住；
    连续性由这里的锁存逻辑负责（present 只有明确「消除」才解除）。
    """
    state = _state(case_id)
    row = rows[index]
    seq = int(row["seq"])
    candidates = candidates_for_frame(row)
    risks: Dict[str, Any] = {}

    for category in CATEGORIES:
        if category not in candidates:
            previous = prev_risks.get(category) or {}
            if previous.get("status") == "present":
                risks[category] = dict(previous)
            else:
                risks[category] = aj._blank_block("分类未命中：本帧无该类相关变化")
            continue

        with _LOCK:
            # 独立帧：不传此前输出，避免锚定
            messages = aj.ra.build_messages(rows, [], index, aj.CN[category], "无")
            response = aj.ra.call_model(
                messages, state.key, state.base, state.model,
                label=f"{case_id}/seq{seq}/{aj.CN[category]}",
            )
            content, _usage = aj.ra.extract_content(response)
            text = aj.ra.clean_content(content)
            state.calls += 1
            aj.ra.check_content(text, seq, aj.CN[category], "无", rows, index)
            block = aj._parse_block(text, rows, index, category)
            # 锁存：风险一旦成立就保持，只有模型明确「消除」才解除
            previous = prev_risks.get(category) or {}
            fields = aj.ra.parse_fields(text)
            resolved = (fields.get("状态") or "").strip() == "消除"
            if previous.get("status") == "present" and block.get("status") != "present" and not resolved:
                block = dict(previous)
            risks[category] = block

    # 定级规则：与数据集链路统一，用帧级等级规则（竞争起点 + 停滞证据）
    if state.comp_onset is None and risks["competition"]["status"] == "present":
        state.comp_onset = seq
    from src.risk_core.level_rule import frame_level

    level = frame_level(risks, 0.5, state.comp_onset)
    for category in CATEGORIES:
        if risks[category]["status"] != "absent":
            risks[category] = dict(risks[category], level=level)

    return risks


def call_count(case_id: str) -> int:
    state = _STATES.get(case_id)
    return state.calls if state else 0
