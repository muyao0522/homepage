# -*- coding: utf-8 -*-
"""模块一：读数据（加载与规范化）。

把 features.jsonl 变成有序的「帧」，每个变化项保留原始值与可读文本两种形态。
严格不做风险判断，不做「分组→五类」映射。

    from src.memory.loader import load_case
    frames, issues = load_case(path)
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

STAGES = ("需求确认", "方案探讨", "价值验证", "商务合同")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ChangeItem:
    seq: int
    idx: int
    field: str
    group: str
    subfield: str
    label: str
    old_raw: Any
    old_text: str
    new_raw: Any
    new_text: str
    new_type: str
    quote: str


@dataclass
class Frame:
    case_id: str
    seq: int
    after_visit: int
    date: str
    stage_before: str
    stage_after: str
    stage_changed: bool
    cadence: Dict[str, Any]
    changes: List[ChangeItem] = field(default_factory=list)
    no_change: bool = False
    valid: bool = True
    issues: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class LoadIssue:
    level: str  # A 致命 / B 降级 / C 记录
    code: str
    case_id: str
    seq: int
    idx: Optional[int]
    field: Optional[str]
    detail: str


def value_text(value: Any) -> str:
    """三种形态统一成可读文本；原始值另行保留。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "；".join(value_text(v) for v in value)
    if isinstance(value, dict):
        return "；".join(f"{k}：{value_text(v)}" for k, v in value.items())
    return str(value)


def value_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    return type(value).__name__


def split_field(field_name: str) -> Tuple[str, str]:
    if not field_name:
        return "", ""
    if "." not in field_name:
        return field_name, ""
    head, _, tail = field_name.partition(".")
    return head, tail


def _load_lines(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8-sig").splitlines() if l.strip()]


def load_case(path: str | Path) -> Tuple[List[Frame], List[LoadIssue]]:
    """读取一个案例目录（或 features.jsonl），返回帧序列与问题清单。"""
    p = Path(path)
    if p.is_dir():
        p = p / "features.jsonl"
    return frames_from_rows(_load_lines(p))


def frames_from_rows(rows: List[Dict[str, Any]]) -> Tuple[List[Frame], List[LoadIssue]]:
    """把行列表规范化为帧（供 HTTP 追加帧等场景直接复用）。"""
    frames: List[Frame] = []
    issues: List[LoadIssue] = []
    seen = set()

    for row in rows:
        case_id = str(row.get("case_id") or "")
        seq = row.get("seq")
        if not case_id or not isinstance(seq, int) or isinstance(seq, bool):
            issues.append(LoadIssue("A", "MISSING_ID", case_id or "?", -1, None, None, "缺少 case_id 或 seq"))
            continue
        if seq in seen:
            issues.append(LoadIssue("A", "DUP_SEQ", case_id, seq, None, None, "同一案例帧号重复"))
            continue
        seen.add(seq)

        date = str(row.get("date") or "")
        if not _DATE.match(date):
            issues.append(LoadIssue("B", "BAD_DATE", case_id, seq, None, None, f"日期无法解析：{date!r}"))

        raw_changes = row.get("changes")
        if not isinstance(raw_changes, list):
            issues.append(LoadIssue("A", "CHANGES_NOT_LIST", case_id, seq, None, None, "changes 不是列表"))
            raw_changes = []

        items: List[ChangeItem] = []
        for idx, ch in enumerate(raw_changes, start=1):
            if not isinstance(ch, dict):
                issues.append(LoadIssue("B", "CHANGE_NOT_DICT", case_id, seq, idx, None, "变化项不是对象"))
                continue
            field_name = str(ch.get("field") or "")
            if not field_name:
                issues.append(LoadIssue("B", "EMPTY_FIELD", case_id, seq, idx, None, "项目名为空"))
            quote = ch.get("evidence")
            if not isinstance(quote, str):
                issues.append(LoadIssue("A", "QUOTE_NOT_TEXT", case_id, seq, idx, field_name, "原话不是文本"))
                quote = ""
            group, subfield = split_field(field_name)
            items.append(
                ChangeItem(
                    seq=seq,
                    idx=idx,
                    field=field_name,
                    group=group,
                    subfield=subfield,
                    label=str(ch.get("label") or ""),
                    old_raw=ch.get("old"),
                    old_text=value_text(ch.get("old")),
                    new_raw=ch.get("new"),
                    new_text=value_text(ch.get("new")),
                    new_type=value_type(ch.get("new")),
                    quote=quote,
                )
            )

        if not raw_changes:
            issues.append(LoadIssue("C", "NO_CHANGE", case_id, seq, None, None, "该帧无变化"))

        cadence = row.get("cadence")
        if not isinstance(cadence, dict):
            issues.append(LoadIssue("B", "BAD_CADENCE", case_id, seq, None, None, "节奏字段不是对象"))
            cadence = {}

        frames.append(
            Frame(
                case_id=case_id,
                seq=seq,
                after_visit=int(row.get("after_visit") or 0),
                date=date,
                stage_before=str(row.get("stage_before") or ""),
                stage_after=str(row.get("stage_after") or ""),
                stage_changed=bool(row.get("stage_changed")),
                cadence=cadence,
                changes=items,
                no_change=not items,
                valid=True,
                issues=[],
            )
        )

    frames.sort(key=lambda f: f.seq)
    return frames, issues
