# -*- coding: utf-8 -*-
"""External contract for StrategyBundle JSON.

``validator.validate_bundle`` checks content and anchors while generating a
bundle.  This module freezes the shape that downstream consumers (UI, report,
outcome linkage) can rely on, and adds contract-specific checks:

- ``contract_version`` is present and matches;
- the bundle is JSON-serializable;
- rule-based main-risk fields (``priority_band/priority_rule/tie``) are present
  and internally consistent;
- v2 keeps the A/B strategy shape.

The checker intentionally does not re-run snapshot evidence matching; that is
the validator's job when a snapshot is available.
"""
from __future__ import annotations

import json

from .main_risk import PRIORITY_BANDS, RULE_LABELS
from .validator import validate_bundle

CONTRACT_VERSION = "strategy_bundle_v2"

TOP_LEVEL_REQUIRED = (
    "contract_version",
    "case_id",
    "seq",
    "mode",
    "main_risk",
    "secondary_risks",
    "strategies",
    "comparison",
    "next_visit",
    "pending_questions",
    "fact_boundary",
)

STRATEGY_IDS = ("A", "B")


def _contract_checks(bundle: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    version = bundle.get("contract_version")
    if version != CONTRACT_VERSION:
        errors.append(
            f"contract_version must be {CONTRACT_VERSION!r}, got {version!r}"
        )

    unknown = sorted(set(bundle) - set(TOP_LEVEL_REQUIRED))
    if unknown:
        warnings.append(f"unknown top-level fields: {', '.join(unknown)}")

    try:
        json.dumps(bundle, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        errors.append(f"bundle is not JSON-serializable: {exc}")

    main = bundle.get("main_risk")
    if isinstance(main, dict):
        band = main.get("priority_band")
        if band not in set(PRIORITY_BANDS) | {"absent"}:
            errors.append("main_risk.priority_band invalid")
        if main.get("priority_rule") not in RULE_LABELS:
            errors.append("main_risk.priority_rule invalid")
        if not isinstance(main.get("tie"), bool):
            errors.append("main_risk.tie must be a boolean")
        runner_up = main.get("runner_up")
        if "runner_up" not in main:
            errors.append("main_risk.runner_up must be present (object or null)")
        if runner_up is not None:
            if not isinstance(runner_up, dict):
                errors.append("main_risk.runner_up must be an object or null")
            else:
                runner_band = runner_up.get("priority_band")
                if runner_band not in set(PRIORITY_BANDS) | {"absent"}:
                    errors.append("main_risk.runner_up.priority_band invalid")
                if runner_up.get("priority_rule") not in RULE_LABELS:
                    errors.append("main_risk.runner_up.priority_rule invalid")
                if main.get("tie") is True and runner_band != band:
                    errors.append(
                        "main_risk.tie requires runner_up in the same priority band"
                    )
                if main.get("tie") is False and runner_band == band:
                    errors.append(
                        "main_risk.tie must be true when runner_up has the same band"
                    )
        elif main.get("tie") is True:
            errors.append("main_risk.tie requires a runner_up")

    strategies = bundle.get("strategies")
    if isinstance(strategies, list):
        if len(strategies) != 2:
            errors.append(
                f"contract {CONTRACT_VERSION} requires exactly two strategies"
            )
        ids = [
            item.get("id")
            for item in strategies
            if isinstance(item, dict)
        ]
        if (
            len(ids) != len(STRATEGY_IDS)
            or not all(isinstance(item, str) for item in ids)
            or sorted(ids) != list(STRATEGY_IDS)
        ):
            errors.append(
                f"contract {CONTRACT_VERSION} requires strategy ids A and B"
            )

    return errors, warnings


def check_bundle(bundle: dict) -> dict:
    """Check one StrategyBundle against the external v2 contract."""
    try:
        base = validate_bundle(bundle, None)
    except Exception as exc:  # malformed external JSON must not crash the checker
        base = {
            "ok": False,
            "errors": [f"validator failed: {type(exc).__name__}: {exc}"],
            "warnings": [],
        }
    errors = list(base["errors"])
    warnings = list(base["warnings"])
    if isinstance(bundle, dict):
        extra_errors, extra_warnings = _contract_checks(bundle)
        errors += extra_errors
        warnings += extra_warnings
    return {
        "ok": not errors,
        "contract_version": CONTRACT_VERSION,
        "errors": errors,
        "warnings": warnings,
    }


def check_bundles(bundles: list[dict]) -> dict:
    """Check a batch and return a summary plus per-bundle results."""
    results = []
    for index, bundle in enumerate(bundles):
        result = check_bundle(bundle)
        entry = {
            "index": index,
            "case_id": bundle.get("case_id") if isinstance(bundle, dict) else None,
            "seq": bundle.get("seq") if isinstance(bundle, dict) else None,
            **result,
        }
        results.append(entry)
    passed = sum(1 for item in results if item["ok"])
    return {
        "contract_version": CONTRACT_VERSION,
        "checked": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "ok": passed == len(results),
        "results": results,
    }


def render_contract_report(report: dict) -> str:
    """Render a batch contract report as Markdown."""
    lines = [
        "# StrategyBundle 输出契约检查",
        "",
        f"> 契约版本：`{report['contract_version']}`",
        "",
        "## 1. 汇总",
        "",
        "| 指标 | 值 |",
        "| --- | ---: |",
        f"| 检查数量 | {report['checked']} |",
        f"| 通过 | {report['passed']} |",
        f"| 失败 | {report['failed']} |",
        "",
        "## 2. 逐条结果",
        "",
        "| case | seq | 结果 | 错误数 | 警告数 | 首个错误 |",
        "| --- | ---: | --- | ---: | ---: | --- |",
    ]
    for item in report["results"]:
        first_error = item["errors"][0] if item["errors"] else ""
        lines.append(
            f"| {item.get('case_id') or '-'} | {item.get('seq') or '-'} | "
            f"{'通过' if item['ok'] else '失败'} | {len(item['errors'])} | "
            f"{len(item['warnings'])} | {first_error} |"
        )
    lines += [
        "",
        "## 3. 说明",
        "",
        "- 契约检查只验证外部 JSON 结构、版本和交叉引用；证据锚点与事实边界由 `validator.py` 在生成时检查。",
        "- 下游消费者应只依赖本契约中的字段；新增字段需要提升 `contract_version`。",
    ]
    return "\n".join(lines).rstrip() + "\n"
