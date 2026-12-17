# -*- coding: utf-8 -*-
"""T4 strategy-side what-if analysis.

Business question:
    "If the budget is approved / the decision maker is met / the competitor
     exits / the deadline is extended, how do the main risk and strategies
     change, and which risks remain?"

This module only changes the strategy-side snapshot and re-runs T3.  Outcome
prediction is intentionally out of scope; the outcome owner can plug in later.
"""
from __future__ import annotations

from copy import deepcopy

from .main_risk import BAND_LABELS, RULE_LABELS, band_priority
from .pipeline import generate_strategies_checked
from .render import render_card
from .snapshot import CATEGORIES, LEVELS, STATUSES, normalize_snapshot

PRESETS: dict[str, dict] = {
    "budget_approved": {
        "name": "预算获批",
        "description": "假设预算已获批，budget 风险降为 absent/low",
        "changes": {
            "budget": {
                "status": "absent",
                "level": "low",
                "claim": "what-if：财务已批复预算",
                "evidence": [],
                "gaps": [],
            }
        },
    },
    "decision_maker_met": {
        "name": "见到拍板人",
        "description": "假设已与拍板人确认方向，decision_chain 风险降为 absent/low",
        "changes": {
            "decision_chain": {
                "status": "absent",
                "level": "low",
                "claim": "what-if：已与拍板人确认方向",
                "evidence": [],
                "gaps": [],
            }
        },
    },
    "competitor_exit": {
        "name": "竞品退出",
        "description": "假设竞品退出或不再参与，competition 风险降为 absent/low",
        "changes": {
            "competition": {
                "status": "absent",
                "level": "low",
                "claim": "what-if：竞品已退出",
                "evidence": [],
                "gaps": [],
            }
        },
    },
    "deadline_extended": {
        "name": "时间放宽",
        "description": "假设客户同意节点后移，timeline 风险降为 absent/low",
        "changes": {
            "timeline": {
                "status": "absent",
                "level": "low",
                "claim": "what-if：客户同意节点后移",
                "evidence": [],
                "gaps": [],
            }
        },
    },
    "budget_frozen": {
        "name": "预算冻结",
        "description": "假设预算被冻结，budget 风险升为 present/critical",
        "changes": {
            "budget": {
                "status": "present",
                "level": "critical",
                "claim": "what-if：预算被冻结",
                "evidence": [{"quote": "what-if：预算被冻结"}],
                "gaps": ["解冻时间", "替代预算来源", "审批人态度"],
            }
        },
    },
    "champion_transferred": {
        "name": "关键人调岗",
        "description": "假设关键人调岗，relationship 风险升为 present/critical",
        "changes": {
            "relationship": {
                "status": "present",
                "level": "critical",
                "claim": "what-if：关键人调岗",
                "evidence": [{"quote": "what-if：关键人调岗"}],
                "gaps": ["新负责人", "交接计划", "支持力度"],
            }
        },
    },
    "competitor_poc_started": {
        "name": "竞品开始 POC",
        "description": "假设竞品开始 POC，competition 风险升为 present/critical",
        "changes": {
            "competition": {
                "status": "present",
                "level": "critical",
                "claim": "what-if：竞品开始 POC",
                "evidence": [{"quote": "what-if：竞品开始 POC"}],
                "gaps": ["POC 范围", "客户评估标准", "竞品价格"],
            }
        },
    },
    "decision_path_blocked": {
        "name": "评审卡住",
        "description": "假设客户内部评审卡住，decision_chain 风险升为 present/critical",
        "changes": {
            "decision_chain": {
                "status": "present",
                "level": "critical",
                "claim": "what-if：评审卡住",
                "evidence": [{"quote": "what-if：评审卡住"}],
                "gaps": ["卡点环节", "升级路径", "拍板人态度"],
            }
        },
    },
}


class WhatIfError(ValueError):
    """Raised when a what-if patch is malformed."""


def _resolve_patch(preset: str | dict) -> tuple[str, dict]:
    if isinstance(preset, str):
        if preset not in PRESETS:
            raise WhatIfError(f"unknown preset: {preset}; choose from {sorted(PRESETS)}")
        return preset, deepcopy(PRESETS[preset])
    if isinstance(preset, dict):
        if not isinstance(preset.get("changes"), dict):
            raise WhatIfError("custom patch must contain a changes object")
        return str(preset.get("name") or "custom"), deepcopy(preset)
    raise WhatIfError("preset must be a preset name or a patch object")


def apply_condition_change(snapshot: dict, patch: str | dict) -> dict:
    """Apply a what-if patch to a raw snapshot.

    Only the categories listed in patch["changes"] are modified; every other
    risk is deep-copied unchanged.  This is what T4 requires: "未变化的风险仍保留".
    """
    _, resolved = _resolve_patch(patch)
    changes = resolved.get("changes")
    if not isinstance(changes, dict) or not changes:
        raise WhatIfError("patch.changes must be a non-empty object")

    patched = deepcopy(snapshot)
    risks = patched.get("risks")
    if not isinstance(risks, dict):
        raise WhatIfError("snapshot.risks must be an object")

    for category, change in changes.items():
        if category not in CATEGORIES:
            raise WhatIfError(f"unknown risk category: {category}")
        if not isinstance(change, dict):
            raise WhatIfError(f"patch.changes.{category} must be an object")
        status = change.get("status")
        level = change.get("level")
        if status not in STATUSES:
            raise WhatIfError(f"patch.changes.{category}.status must be one of {STATUSES}")
        if level not in LEVELS:
            raise WhatIfError(f"patch.changes.{category}.level must be one of {LEVELS}")

        risk = risks.get(category)
        if not isinstance(risk, dict):
            risk = {}
            risks[category] = risk
        risk["status"] = status
        risk["level"] = level
        claim = str(change.get("claim") or risk.get("claim") or "")
        if "claim" in change:
            risk["claim"] = claim
        if "gaps" in change:
            risk["gaps"] = deepcopy(change.get("gaps") or [])
        if "confidence" in change:
            risk["confidence"] = change.get("confidence")

        evidence = deepcopy(change.get("evidence")) if "evidence" in change else None
        if status == "present":
            if not isinstance(evidence, list):
                evidence = []
            if not evidence:
                evidence = [
                    {
                        "seq": patched.get("seq"),
                        "quote": claim or f"what-if：{category}条件变化",
                    }
                ]
            normalized = []
            for item in evidence:
                if not isinstance(item, dict):
                    continue
                seq = item.get("seq")
                if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
                    seq = patched.get("seq")
                quote = item.get("quote") or claim or f"what-if：{category}条件变化"
                normalized.append({**item, "seq": seq, "quote": quote})
            risk["evidence"] = normalized
            # A hypothetical present risk starts at the current seq.
            risk["onset_seq"] = patched.get("seq")
        else:
            if evidence is not None:
                risk["evidence"] = evidence
            risk.pop("onset_seq", None)

    return patched


def _risk_state(norm_snapshot: dict, category: str) -> dict:
    risk = norm_snapshot["risks"][category]
    return {
        "category": category,
        "status": risk["status"],
        "level": risk["level"],
    }


def _risk_detail(norm_snapshot: dict, category: str) -> dict:
    risk = norm_snapshot["risks"][category]
    return {
        "category": category,
        "status": risk["status"],
        "level": risk["level"],
        "claim": risk.get("claim", ""),
        "gaps": list(risk.get("gaps", [])),
    }


def _strategy_summary(bundle: dict) -> list[dict]:
    return [
        {"id": item["id"], "name": item["name"], "archetype": item["archetype"]}
        for item in bundle["strategies"]
    ]


def _risk_summary(bundle: dict) -> dict:
    main = bundle["main_risk"]
    return {
        "category": main["category"],
        "status": main["status"],
        "level": main["level"],
        "priority_band": main.get("priority_band"),
        "priority_rule": main.get("priority_rule"),
        "tie": main.get("tie"),
    }


def _summary(
    before_bundle: dict,
    after_bundle: dict,
    changed: list[dict],
    changed_details: list[dict],
    unchanged: list[dict],
    patch: dict,
) -> str:
    before_main = before_bundle["main_risk"]
    after_main = after_bundle["main_risk"]
    parts = [str(patch.get("description") or "条件发生变化")]

    if before_main["category"] != after_main["category"]:
        parts.append(
            f"主风险从 {before_main['category']} 变为 {after_main['category']}"
        )
        unchanged_categories = {item["category"] for item in unchanged}
        if after_main["category"] in unchanged_categories:
            parts.append(
                f"{after_main['category']} 的状态未变，但在剩余风险中优先级最高"
            )
    elif (
        before_main["status"] != after_main["status"]
        or before_main["level"] != after_main["level"]
    ):
        parts.append(
            f"主风险仍为 {after_main['category']}，等级从 "
            f"{before_main['status']}/{before_main['level']} 变为 "
            f"{after_main['status']}/{after_main['level']}"
        )
    else:
        parts.append(f"主风险仍为 {after_main['category']}，方向未变")

    if changed:
        changed_text = "、".join(
            f"{item['category']}（{item['before']['status']}/{item['before']['level']}"
            f" → {item['after']['status']}/{item['after']['level']}）"
            for item in changed
        )
        parts.append(f"变化的风险：{changed_text}")
    elif changed_details:
        detail_text = "、".join(
            f"{item['category']}（{', '.join(item['fields'])}）"
            for item in changed_details
        )
        parts.append(f"风险状态未变，但说明/缺口更新：{detail_text}")
    else:
        parts.append("没有风险状态发生变化")

    if unchanged:
        parts.append(
            "状态未变化的风险：" + "、".join(item["category"] for item in unchanged)
        )

    before_archetypes = [item["archetype"] for item in before_bundle["strategies"]]
    after_archetypes = [item["archetype"] for item in after_bundle["strategies"]]
    if before_archetypes != after_archetypes:
        parts.append(
            "策略从 " + " / ".join(before_archetypes) + " 调整为 " + " / ".join(after_archetypes)
        )
    else:
        parts.append("策略组合保持不变")

    parts.append("本结果为策略侧 what-if，不代表结局预测")
    return "；".join(parts) + "。"


def build_diff(
    before_bundle: dict,
    after_bundle: dict,
    before_norm: dict,
    after_norm: dict,
    patch: dict,
) -> dict:
    changed = []
    changed_details = []
    unchanged = []
    for category in CATEGORIES:
        before = _risk_state(before_norm, category)
        after = _risk_state(after_norm, category)
        if before["status"] != after["status"] or before["level"] != after["level"]:
            changed.append({"category": category, "before": before, "after": after})

        detail_before = _risk_detail(before_norm, category)
        detail_after = _risk_detail(after_norm, category)
        fields = [
            key
            for key in ("status", "level", "claim", "gaps")
            if detail_before[key] != detail_after[key]
        ]
        if fields:
            changed_details.append(
                {
                    "category": category,
                    "fields": fields,
                    "before": detail_before,
                    "after": detail_after,
                }
            )
        else:
            unchanged.append(after)

    return {
        "main_risk": {
            "before": _risk_summary(before_bundle),
            "after": _risk_summary(after_bundle),
            "changed": before_bundle["main_risk"]["category"]
            != after_bundle["main_risk"]["category"],
        },
        "strategies": {
            "before": _strategy_summary(before_bundle),
            "after": _strategy_summary(after_bundle),
            "changed": [item["archetype"] for item in before_bundle["strategies"]]
            != [item["archetype"] for item in after_bundle["strategies"]],
        },
        "recommendation": {
            "before": before_bundle["comparison"]["recommendation"],
            "after": after_bundle["comparison"]["recommendation"],
        },
        "mode": {
            "before": before_bundle["mode"],
            "after": after_bundle["mode"],
        },
        "pending_questions": {
            "before": before_bundle["pending_questions"],
            "after": after_bundle["pending_questions"],
        },
        "changed_risks": changed,
        "changed_details": changed_details,
        "unchanged_risks": unchanged,
        "summary": _summary(
            before_bundle,
            after_bundle,
            changed,
            changed_details,
            unchanged,
            patch,
        ),
    }


# Review flags mean the patch/result needs a human look; info flags only
# describe an expected but noteworthy response shape.
REVIEW_FLAGS = {"TARGET_NOT_CHANGED", "NO_EFFECT"}
INFO_FLAGS = {"MAIN_CHANGED_STRATEGY_SAME", "STRATEGY_CHANGED_MAIN_SAME"}


def classify_response(result: dict) -> dict:
    """Classify how the strategy responded to a what-if patch."""
    diff = result["diff"]
    patch = result["patch"]
    targets = list((patch.get("changes") or {}).keys())
    detail_categories = {
        item["category"] for item in diff.get("changed_details", [])
    }
    status_categories = {
        item["category"] for item in diff.get("changed_risks", [])
    }
    target_changed = bool(targets) and all(
        category in detail_categories for category in targets
    )
    main_changed = bool(diff["main_risk"]["changed"])
    strategy_changed = bool(diff["strategies"]["changed"])

    if not diff.get("changed_details"):
        response_type = "no_effect"
    elif main_changed or strategy_changed:
        response_type = "main_or_strategy_changed"
    elif not diff.get("changed_risks"):
        response_type = "detail_only"
    else:
        response_type = "status_changed_only"

    before_risks = (result.get("before_snapshot") or {}).get("risks") or {}
    after_risks = (result.get("after_snapshot") or {}).get("risks") or {}
    directions = []
    for category in targets:
        change = (patch.get("changes") or {}).get(category) or {}
        status = change.get("status")
        level = change.get("level")
        before = before_risks.get(category)
        after = after_risks.get(category)
        if before and after:
            before_band = band_priority(before["status"], before["level"])
            after_band = band_priority(after["status"], after["level"])
            if after_band < before_band:
                directions.append("up")
                continue
            if after_band > before_band:
                directions.append("down")
                continue
        # The band did not move (e.g. already critical): fall back to the
        # semantic direction of the patch itself.
        if status == "absent" or level == "low":
            directions.append("down")
        elif status == "present" and level in ("high", "critical"):
            directions.append("up")
        else:
            directions.append("flat")
    if not directions:
        direction = "unknown"
    elif len(set(directions)) == 1:
        direction = directions[0]
    else:
        direction = "mixed"

    flags = []
    if not target_changed:
        flags.append("TARGET_NOT_CHANGED")
    if response_type == "no_effect":
        flags.append("NO_EFFECT")
    if main_changed and not strategy_changed:
        flags.append("MAIN_CHANGED_STRATEGY_SAME")
    if strategy_changed and not main_changed:
        flags.append("STRATEGY_CHANGED_MAIN_SAME")

    return {
        "response_type": response_type,
        "targets": targets,
        "target_changed": target_changed,
        "status_categories": sorted(status_categories),
        "direction": direction,
        "flags": flags,
        "review_flags": [flag for flag in flags if flag in REVIEW_FLAGS],
        "info_flags": [flag for flag in flags if flag in INFO_FLAGS],
    }


def run_what_if(snapshot: dict, preset: str | dict) -> dict:
    """Run a strategy-side what-if and return before/after bundles plus diff."""
    preset_name, patch = _resolve_patch(preset)
    before = generate_strategies_checked(snapshot)
    after_raw = apply_condition_change(snapshot, patch)
    after = generate_strategies_checked(after_raw)
    diff = build_diff(
        before["bundle"],
        after["bundle"],
        before["normalized_snapshot"],
        after["normalized_snapshot"],
        patch,
    )
    result = {
        "preset": preset_name,
        "patch": patch,
        "before": before["bundle"],
        "after": after["bundle"],
        "before_validation": before["validation"],
        "after_validation": after["validation"],
        "diff": diff,
        "before_snapshot": before["normalized_snapshot"],
        "after_snapshot": after_raw,
    }
    result["response"] = classify_response(result)
    return result


def render_what_if(result: dict) -> str:
    """Render a what-if result as a human-readable markdown report."""
    diff = result["diff"]
    patch = result["patch"]
    before_main = diff["main_risk"]["before"]
    after_main = diff["main_risk"]["after"]

    lines = [
        f"# 情境变化分析：{result['after']['case_id']} · seq {result['after']['seq']} · {patch.get('name', result['preset'])}",
        "",
        f"> {patch.get('description', '')}",
        "",
        "## 结论摘要",
        "",
        diff["summary"],
        "",
        "## 主风险变化",
        "",
        "| | 类别 | 状态 | 等级 | 优先级带 | 判定规则 | 同带次优 |",
        "|---|---|---|---|---|---|---|",
        f"| 变化前 | {before_main['category']} | {before_main['status']} | {before_main['level']} | "
        f"{BAND_LABELS.get(before_main.get('priority_band'), before_main.get('priority_band', '-'))} | "
        f"{RULE_LABELS.get(before_main.get('priority_rule'), before_main.get('priority_rule', '-'))} | "
        f"{'是' if before_main.get('tie') else '否'} |",
        f"| 变化后 | {after_main['category']} | {after_main['status']} | {after_main['level']} | "
        f"{BAND_LABELS.get(after_main.get('priority_band'), after_main.get('priority_band', '-'))} | "
        f"{RULE_LABELS.get(after_main.get('priority_rule'), after_main.get('priority_rule', '-'))} | "
        f"{'是' if after_main.get('tie') else '否'} |",
        "",
        "## 策略变化",
        "",
        "| | 策略 A | 策略 B | 推荐 |",
        "|---|---|---|---|",
        "| 变化前 | {a} | {b} | {r} |".format(
            a=diff["strategies"]["before"][0]["name"] + f"（{diff['strategies']['before'][0]['archetype']}）",
            b=diff["strategies"]["before"][1]["name"] + f"（{diff['strategies']['before'][1]['archetype']}）",
            r=diff["recommendation"]["before"],
        ),
        "| 变化后 | {a} | {b} | {r} |".format(
            a=diff["strategies"]["after"][0]["name"] + f"（{diff['strategies']['after'][0]['archetype']}）",
            b=diff["strategies"]["after"][1]["name"] + f"（{diff['strategies']['after'][1]['archetype']}）",
            r=diff["recommendation"]["after"],
        ),
        "",
        "## 风险变化",
        "",
    ]
    if diff["changed_risks"]:
        lines += [
            "| 类别 | 变化前 | 变化后 |",
            "| --- | --- | --- |",
        ]
        for item in diff["changed_risks"]:
            lines.append(
                f"| {item['category']} | {item['before']['status']}/{item['before']['level']} | "
                f"{item['after']['status']}/{item['after']['level']} |"
            )
    else:
        lines.append("- 没有风险状态（status/level）发生变化")

    status_changed = {item["category"] for item in diff["changed_risks"]}
    detail_only = [
        item
        for item in diff.get("changed_details", [])
        if item["category"] not in status_changed
    ]
    if detail_only:
        lines += ["", "### 说明/缺口变化", ""]
        for item in detail_only:
            lines.append(
                f"- {item['category']}：{', '.join(item['fields'])}"
            )

    lines += [
        "",
        "## 未变化的风险（状态未变，仍保留）",
        "",
        "| 类别 | 状态 | 等级 |",
        "|---|---|---|",
    ]
    for item in diff["unchanged_risks"]:
        lines.append(f"| {item['category']} | {item['status']} | {item['level']} |")

    lines += [
        "",
        "## 待确认变化",
        "",
        f"- 变化前：{'、'.join(diff['pending_questions']['before']) or '无'}",
        f"- 变化后：{'、'.join(diff['pending_questions']['after']) or '无'}",
        "",
        f"- 变化前校验：{'通过' if result['before_validation']['ok'] else '失败'}",
        f"- 变化后校验：{'通过' if result['after_validation']['ok'] else '失败'}",
        "",
        "## 变化后的完整策略卡",
        "",
        render_card(result["after"]),
    ]
    return "\n".join(lines).rstrip() + "\n"


def render_matrix_report(index: list[dict]) -> str:
    """Render a summary of many what-if runs (cases x presets)."""
    total = len(index)
    ok_count = sum(1 for item in index if item.get("after_validation_ok"))
    main_changed = sum(
        1
        for item in index
        if item["before_main"]["category"] != item["after_main"]["category"]
    )
    main_changed_tie = sum(
        1
        for item in index
        if item["before_main"]["category"] != item["after_main"]["category"]
        and item["after_main"].get("tie")
    )
    strategy_changed = sum(
        1
        for item in index
        if [s["archetype"] for s in item["strategies_before"]]
        != [s["archetype"] for s in item["strategies_after"]]
    )
    status_changed = sum(1 for item in index if item.get("changed_risks"))
    detail_only = sum(
        1
        for item in index
        if not item.get("changed_risks") and item.get("changed_details")
    )
    noop = sum(1 for item in index if not item.get("changed_details"))
    audit_ok = sum(1 for item in index if item.get("after_self_audit_ok"))
    target_changed = sum(1 for item in index if item.get("target_changed"))
    category_counts: dict[str, int] = {}
    for item in index:
        for change in item.get("changed_details", []):
            category = change.get("category")
            if category:
                category_counts[category] = category_counts.get(category, 0) + 1
    response_counts: dict[str, int] = {}
    for item in index:
        response_type = item.get("response_type", "unknown")
        response_counts[response_type] = response_counts.get(response_type, 0) + 1
    def _review_needed(item: dict) -> bool:
        flags = set(item.get("response_flags") or [])
        return bool(flags & REVIEW_FLAGS) or not item.get("after_self_audit_ok", True)

    flagged = [
        item
        for item in index
        if item.get("response_flags") or not item.get("after_self_audit_ok", True)
    ]
    review_count = sum(1 for item in flagged if _review_needed(item))
    info_count = len(flagged) - review_count

    lines = [
        "# 策略侧 what-if 情景矩阵",
        "",
        "## 1. 汇总",
        "",
        "| 指标 | 值 |",
        "| --- | ---: |",
        f"| 情景数 | {total} |",
        f"| 变化后校验通过 | {ok_count}/{total} |",
        f"| 主风险变化 | {main_changed} |",
        f"| 主风险变化（变化后同带） | {main_changed_tie} |",
        f"| 策略组合变化 | {strategy_changed} |",
        f"| 风险状态变化 | {status_changed} |",
        f"| 仅说明/缺口变化 | {detail_only} |",
        f"| 无变化 | {noop} |",
        f"| 目标类别已改变 | {target_changed}/{total} |",
        f"| 变化后 13 项自审通过 | {audit_ok}/{total} |",
        f"| 需复核情景 | {review_count} |",
        f"| 仅提示情景 | {info_count} |",
        "",
        "## 2. 变化类别分布",
        "",
        "| 类别 | 次数 |",
        "| --- | ---: |",
    ]
    if category_counts:
        for category, count in sorted(
            category_counts.items(), key=lambda item: (-item[1], item[0])
        ):
            lines.append(f"| {category} | {count} |")
    else:
        lines.append("| 无 | 0 |")

    lines += [
        "",
        "## 3. 响应类型",
        "",
        "| 响应类型 | 次数 |",
        "| --- | ---: |",
    ]
    for response_type, count in sorted(
        response_counts.items(), key=lambda item: (-item[1], item[0])
    ):
        lines.append(f"| {response_type} | {count} |")

    lines += [
        "",
        "## 4. 提示与复核情景",
        "",
        "- 需复核：目标未变化、无效果、自审失败。",
        "- 仅提示：主风险与策略变化不同步，属于可解释的响应形态，供快速浏览。",
        "",
    ]
    if flagged:
        lines += [
            "| 级别 | case | preset | 响应类型 | flags | 自审失败项 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for item in flagged:
            level = "复核" if _review_needed(item) else "提示"
            lines.append(
                f"| {level} | {item['case_id']} | {item['preset']} | "
                f"{item.get('response_type', 'unknown')} | "
                f"{', '.join(item.get('response_flags') or []) or '无'} | "
                f"{', '.join(item.get('after_self_audit_failed') or []) or '无'} |"
            )
    else:
        lines.append("- 无")

    lines += [
        "",
        "## 5. 逐情景结果",
        "",
        "| case | preset | 主风险变化 | 策略变化 | 响应 | 变化详情 | 校验 | 自审 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in index:
        before = item["before_main"]["category"]
        after = item["after_main"]["category"]
        strategy_before = "/".join(
            strategy["archetype"] for strategy in item["strategies_before"]
        )
        strategy_after = "/".join(
            strategy["archetype"] for strategy in item["strategies_after"]
        )
        details = item.get("changed_details") or []
        detail_text = "；".join(
            f"{change['category']}:{','.join(change['fields'])}"
            for change in details
        ) or "无"
        lines.append(
            f"| {item['case_id']} | {item['preset']} | {before} → {after} | "
            f"{'是' if strategy_before != strategy_after else '否'} | "
            f"{item.get('response_type', 'unknown')} | "
            f"{detail_text} | {'通过' if item.get('after_validation_ok') else '失败'} | "
            f"{'通过' if item.get('after_self_audit_ok') else '失败'} |"
        )
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"
