# -*- coding: utf-8 -*-
"""官方 evaluate.py 的适配层：把我们的 Agent A / Agent B 接成官方契约。

    predict_risk(feature)      -> RiskSnapshot（Agent A）
    predict_outcome(snapshot)  -> 结局（Agent B，rule 模式）

用法（在仓库根目录）：
    python 测试数据/.../evaluate.py \
        --answers 测试数据/.../01_训练集 \
        --pipeline agentA/tools/official_pipeline.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # sale_agent/
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))
sys.path.insert(0, str(ROOT / "agentA" / "kernel"))

os.environ.setdefault("OUTCOME_MODE", "rule")

import risk_judge  # noqa: E402
from agent_b.outcome import predict_outcome as _predict_outcome  # noqa: E402

DATA_ROOT = Path(os.environ.get(
    "PIPELINE_DATA_ROOT",
    ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集",
))

_CASES: dict[str, dict[int, dict]] = {}


def _case_snapshots(case_id: str) -> dict[int, dict]:
    if case_id not in _CASES:
        snaps = risk_judge.judge_file(DATA_ROOT / case_id)
        _CASES[case_id] = {int(s["seq"]): s for s in snaps}
    return _CASES[case_id]


def predict_risk(feature: dict) -> dict:
    """官方接口：单帧特征 -> RiskSnapshot（内核按整案判，这里按案懒加载后取帧）。"""
    return _case_snapshots(feature["case_id"])[int(feature["seq"])]


def predict_outcome(snapshot: dict) -> dict:
    """官方接口：RiskSnapshot -> 结局（只依赖快照，不读 features）。"""
    return _predict_outcome(snapshot)
