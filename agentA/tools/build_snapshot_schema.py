# -*- coding: utf-8 -*-
"""由 risk_output.schema.json 生成 risk_snapshot.schema.json（保证单条定义不漂移）。"""
from __future__ import annotations

import json
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "5类风险输出格式"
RISK = DIR / "risk_output.schema.json"
SNAP = DIR / "risk_snapshot.schema.json"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]


def main() -> None:
    risk = json.loads(RISK.read_text(encoding="utf-8"))
    definition = {k: v for k, v in risk.items() if k not in ("$schema", "$id", "title")}
    snapshot = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "risk_snapshot_output_v1",
        "title": "Agent A 整帧风险输出（增强版，五类齐全）",
        "type": "object",
        "required": ["case_id", "seq", "context", "risks"],
        "additionalProperties": False,
        "properties": {
            "case_id": {"type": "string", "minLength": 1, "description": "案例 ID"},
            "seq": {"type": "integer", "minimum": 1, "description": "帧号"},
            "context": {
                "type": "object",
                "required": ["stage"],
                "additionalProperties": False,
                "description": "快照上下文。stage=阶段（B 用于阶段加成）；cadence=节奏（B 用 days_since_first 算置信度）",
                "properties": {
                    "stage": {"type": "string", "minLength": 1, "description": "当前阶段：需求确认/方案探讨/价值验证/商务合同"},
                    "cadence": {"type": "object", "description": "节奏信息：days_since_last_change / days_since_first / changes_count"},
                },
            },
            "risks": {
                "type": "object",
                "required": CATS,
                "additionalProperties": False,
                "description": "五类风险，结构完全一致（见 risk_output.schema.json）",
                "properties": {cat: {"$ref": "#/definitions/risk"} for cat in CATS},
            },
        },
        "definitions": {"risk": definition},
    }
    SNAP.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"生成 {SNAP}")


if __name__ == "__main__":
    main()
