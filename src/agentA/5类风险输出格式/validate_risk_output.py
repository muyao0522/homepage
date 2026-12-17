# -*- coding: utf-8 -*-
"""风险输出校验：schema + 交叉字段规则 +（可选）原文核对。

用法：
    python validate_risk_output.py 示例_预算.json
    python validate_risk_output.py risk_snapshot.json
    python validate_risk_output.py snapshot.json --corpus features.jsonl
    python validate_risk_output.py objects.jsonl --prev-lifecycle 无

规则（schema 表达不了的）：
  1. status=absent  -> level 必须 low
  2. status=present -> evidence 至少一条
  3. lifecycle 必须与上一状态构成合法转移（提供 --prev-lifecycle 时）
  4. lifecycle 与 status 的组合必须合法
  5. 提供 corpus 时，evidence[].quote 必须逐字出现；snapshot 里 onset_seq <= seq
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from src.common.schema_check import SchemaError, validate_or_raise  # noqa: E402

RISK_SCHEMA = json.loads((HERE / "risk_output.schema.json").read_text(encoding="utf-8"))
SNAP_SCHEMA = json.loads((HERE / "risk_snapshot.schema.json").read_text(encoding="utf-8"))
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]

TRANSITIONS = {
    "无": {"无", "出现"},
    "消除": {"无", "出现"},
    "出现": {"存续", "转变", "消除"},
    "存续": {"存续", "转变", "消除"},
    "转变": {"存续", "转变", "消除"},
}
LIFECYCLE_STATUS = {
    "出现": {"present", "uncertain"},
    "存续": {"present", "uncertain"},
    "转变": {"present", "uncertain"},
    "消除": {"absent"},
    "无": {"absent", "uncertain"},
}
STATUS_LIFECYCLE = {
    "present": {"出现", "存续", "转变"},
    "uncertain": {"出现", "存续", "转变", "无"},
    "absent": {"消除", "无"},
}


def check_risk(obj: dict, prev_lifecycle: str | None = None, corpus: str | None = None) -> list[str]:
    """返回问题列表；空列表表示通过。"""
    errors: list[str] = []
    try:
        validate_or_raise(obj, RISK_SCHEMA, "RiskOutput")
    except SchemaError as exc:
        return [str(exc)]

    status, level, lifecycle = obj["status"], obj["level"], obj["lifecycle"]
    if status == "absent" and level != "low":
        errors.append(f"status=absent 时 level 必须为 low，实际 {level}")
    if status == "present" and not obj["evidence"]:
        errors.append("status=present 时 evidence 不能为空")
    if lifecycle not in STATUS_LIFECYCLE.get(status, set()):
        errors.append(f"lifecycle={lifecycle} 与 status={status} 组合不合法")
    if prev_lifecycle is not None and lifecycle not in TRANSITIONS.get(prev_lifecycle, set()):
        errors.append(f"lifecycle 不能从 {prev_lifecycle} 转移到 {lifecycle}")

    if corpus is not None:
        for ev in obj["evidence"]:
            if ev["quote"] not in corpus:
                errors.append(f"evidence.seq={ev['seq']} 的引文无法逐字匹配原文：{ev['quote'][:30]}")
    return errors


def check_snapshot(obj: dict, corpus: str | None = None) -> list[str]:
    errors: list[str] = []
    try:
        validate_or_raise(obj, SNAP_SCHEMA, "RiskSnapshot")
    except SchemaError as exc:
        return [str(exc)]
    seq = obj["seq"]
    for cat in CATS:
        risk = obj["risks"][cat]
        if risk["risk_type"] != cat:
            errors.append(f"{cat}: risk_type={risk['risk_type']} 与所在键不一致")
        onset = risk["onset_seq"]
        if onset is not None and onset > seq:
            errors.append(f"{cat}: onset_seq={onset} 晚于当前 seq={seq}")
        if risk["status"] == "present" and onset is None:
            errors.append(f"{cat}: status=present 但 onset_seq 为 null")
        errors.extend(f"{cat}: {e}" for e in check_risk(risk, corpus=corpus))
    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--prev-lifecycle", default=None)
    ap.add_argument("--corpus", default=None, help="features.jsonl 拼接文本，用于逐字核对引文")
    args = ap.parse_args()

    corpus = Path(args.corpus).read_text(encoding="utf-8") if args.corpus else None
    text = Path(args.path).read_text(encoding="utf-8").strip()
    items = ([json.loads(l) for l in text.splitlines() if l.strip()]
             if text.startswith("{") and "\n{" in text else [json.loads(text)])

    failed = 0
    for i, obj in enumerate(items, 1):
        errs = (check_snapshot(obj, corpus) if "risks" in obj
                else check_risk(obj, args.prev_lifecycle, corpus))
        if errs:
            failed += 1
            print(f"[FAIL] 第 {i} 条：")
            for e in errs:
                print(f"   - {e}")
        else:
            print(f"[PASS] 第 {i} 条")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
