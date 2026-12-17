# -*- coding: utf-8 -*-
"""端到端管线 v1：读数据 → 记忆 → 判定内核 → 校验 → 风险入库。

    案例目录 ──loader──▶ 帧 ──CaseMemory──▶ 可检索记忆
                                   │
                                   ▼
                         搭档的 judge（冻结内核）
                                   │
                         官方 schema + V1–V10 校验
                                   │
                                   ▼
                         逐帧 RiskSnapshot（官方契约）
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.agents.rule_judge_adapter import judge_case, load_rows, normalize_snapshots, validate_all
from src.memory.case_memory import CaseMemory, MemoryStore
from src.memory.loader import Frame, LoadIssue, load_case


@dataclass
class CaseResult:
    case_id: str
    frames: List[Frame]
    snapshots: List[Dict[str, Any]]
    issues: List[LoadIssue]
    validation_errors: List[str]
    risk_rows: int
    archive: Dict[str, Any] = field(default_factory=dict)


class PipelineV1:
    """一条案例一条流水线；记忆按案例分区。"""

    def __init__(self, rule_version: str = "risk_judge_v1") -> None:
        self.rule_version = rule_version
        self.store = MemoryStore()

    def run_case(self, case_dir: str | Path) -> CaseResult:
        case_dir = Path(case_dir)
        frames, issues = load_case(case_dir)
        if not frames:
            raise ValueError(f"案例为空或无法解析：{case_dir}")

        case_id = frames[0].case_id
        memory = self.store.get(case_id)
        memory.ingest(frames)
        memory.issues = [f"{i.level}:{i.code}:seq{i.seq}" for i in issues]

        rows = load_rows(case_dir)
        snapshots = normalize_snapshots(judge_case(case_dir))
        errors = validate_all(snapshots, rows)
        risk_rows = memory.add_risks(snapshots, self.rule_version)

        return CaseResult(
            case_id=case_id,
            frames=frames,
            snapshots=snapshots,
            issues=issues,
            validation_errors=errors,
            risk_rows=risk_rows,
            archive=memory.archive(),
        )

    def run_split(self, split_dir: str | Path) -> List[CaseResult]:
        results = []
        for case_dir in sorted(Path(split_dir).glob("case_*")):
            results.append(self.run_case(case_dir))
        return results


def write_snapshots(snapshots: List[Dict[str, Any]], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for snap in snapshots:
            fh.write(json.dumps(snap, ensure_ascii=False) + "\n")
    return out

