# -*- coding: utf-8 -*-
"""Agent A 的路径单一事实源。

所有模块（src / app / tests / tools / kernel）都从这里取路径，不再各自写
`Path(__file__).resolve().parents[N]`。换目录布局或换数据集位置时只改这一个文件。

数据集解析顺序（第一个含 `01_训练集/` 的目录胜出）：
    1. 环境变量 SALE_DATA_ROOT（可直接指向学生包目录，或指向其父目录）
    2. <仓库根>/测试数据/北科大_商机风险诊断_学生包_V3_6+2
    3. <仓库根>/北科大_商机风险诊断_学生包_V3_6+2           （旧布局，兼容）
    4. agentA/北科大_商机风险诊断_学生包_V3_6+2
    5. <仓库根>/测试数据                                    （数据直接摊在测试数据下）
"""
from __future__ import annotations

import os
from pathlib import Path

AGENT_A = Path(__file__).resolve().parent      # src/agentA/


def _find_repo() -> Path:
    """仓库根：同时包含 runtime/ 或 测试数据/ 的最近祖先。"""
    for parent in (AGENT_A, *AGENT_A.parents):
        if (parent / "runtime").is_dir() or (parent / "测试数据").is_dir():
            return parent
    return AGENT_A.parent


REPO = _find_repo()                            # 仓库根

KERNEL_DIR = AGENT_A / "kernel"
DOCS_DIR = AGENT_A / "docs"
EXAMPLES_DIR = AGENT_A / "examples"
SCHEMAS_DIR = AGENT_A / "schemas"
RUNS_DIR = AGENT_A / "runs"
DOCX_DIR = AGENT_A / "docx"

PKG_NAME = "北科大_商机风险诊断_学生包_V3_6+2"


def _candidates():
    env = os.getenv("SALE_DATA_ROOT", "").strip()
    if env:
        base = Path(env).expanduser()
        yield base
        yield base / PKG_NAME
    yield REPO / "测试数据" / PKG_NAME
    yield REPO / PKG_NAME
    yield AGENT_A / PKG_NAME
    yield REPO / "测试数据"


def _resolve_pkg() -> Path:
    for path in _candidates():
        if (path / "01_训练集").is_dir():
            return path
    # 找不到时返回默认位置，由调用方给出明确报错（而不是在这里抛）
    return REPO / "测试数据" / PKG_NAME


PKG = _resolve_pkg()
TRAIN = PKG / "01_训练集"
TEST = PKG / "02_学生测试集"
SCHEMA_PATH = PKG / "schema" / "risk.schema.json"
RISK_OUTPUT_SCHEMA_PATH = SCHEMAS_DIR / "risk_output.schema.json"
RISK_SNAPSHOT_SCHEMA_PATH = SCHEMAS_DIR / "risk_snapshot.schema.json"

__all__ = [
    "AGENT_A",
    "DOCS_DIR",
    "DOCX_DIR",
    "EXAMPLES_DIR",
    "KERNEL_DIR",
    "PKG",
    "PKG_NAME",
    "REPO",
    "RUNS_DIR",
    "SCHEMAS_DIR",
    "RISK_OUTPUT_SCHEMA_PATH",
    "RISK_SNAPSHOT_SCHEMA_PATH",
    "SCHEMA_PATH",
    "TEST",
    "TRAIN",
]
