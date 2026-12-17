# -*- coding: utf-8 -*-
"""帧级风险等级规则（确定性）。

背景
----
金标里的 `level` 是**整帧属性**：同一帧中所有非 absent 类别共用同一个等级；
而让模型自由写等级时，它几乎从不输出 critical（实测 1770 条里只有 11 条），
导致下游结局模型拿不到严重度信号。

本模块只用可观察事实计算等级：
- present / uncertain 的类别集合；
- 帧进度（当前帧 / 该案总帧数）。

规则可读、可审计；不依赖模型输出，也不使用结局标签。
"""
from __future__ import annotations

ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
# 流程被卡住的证据：评审未排期、采购/法务要求补充材料
STALL_KEYWORDS = ("未排期", "补充资质", "补充材料", "停滞")


def frame_level(risks: dict, progress: float, comp_onset: int | None = None) -> str:
    """按 present/uncertain 集合、进度与竞争起点给出该帧的统一等级。

    comp_onset：竞争类首次 present 的帧号。早期竞品（≤20 帧）视为选型窗口威胁，
    直接给 critical；晚期才出现按 medium 处理。
    """
    present = {c for c, v in risks.items() if (v or {}).get("status") == "present"}
    uncertain = {c for c, v in risks.items() if (v or {}).get("status") == "uncertain"}

    # 流程停滞证据优先：评审未排期 / 补充资质 / 补充材料
    stalled = any(
        kw in (ev.get("quote") or "")
        for risk in risks.values()
        for ev in ((risk or {}).get("evidence") or [])
        for kw in STALL_KEYWORDS
    )
    if stalled:
        return "critical" if progress > 0.9 else "high"

    # 预算 + 竞争同时成立：钱和选型都被卡住，直接严重
    if {"budget", "competition"} <= present:
        return "critical"
    # 关键人变动：高风险但通常不至于致命
    if "relationship" in present:
        return "high"
    # 只有决策链：早期信息不足的常态
    if present == {"decision_chain"}:
        return "low"
    # 没有任何 present：信息不足按 medium，完全无信号按 low
    if not present:
        return "medium" if uncertain else "low"
    # 预算单独成立：金额/审批风险通常最重
    if "budget" in present:
        return "critical"
    # 竞争出现：早期竞品算严重，晚期按中等
    if "competition" in present:
        return "critical" if (comp_onset is not None and comp_onset <= 20) else "medium"
    return "medium"


def apply_frame_levels(snapshots: list[dict], total_frames: int) -> list[dict]:
    """把帧级等级写入每个快照：非 absent 统一用帧级等级，absent 保持 low。"""
    total = max(1, int(total_frames))
    first_comp = next(
        (
            int(snap["seq"])
            for snap in snapshots
            if ((snap.get("risks") or {}).get("competition") or {}).get("status") == "present"
        ),
        None,
    )
    for index, snap in enumerate(snapshots):
        risks = snap.get("risks") or {}
        level = frame_level(risks, (index + 1) / total, first_comp)
        for item in risks.values():
            if not isinstance(item, dict):
                continue
            item["level"] = level if item.get("status") != "absent" else "low"
    return snapshots
