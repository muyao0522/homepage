# -*- coding: utf-8 -*-
"""模块 3/4 接入层：把搭档的冻结判定内核接到本项目的契约与治理上。

职责边界：
- 判定逻辑：完全来自 `规则提取/risk_judge.py`（不重写、不改口径、不自己拼 prompt）；
- 本层只做：路径解析、版本指纹核对、官方 schema 校验、证据回溯校验、结果落库。

    from src.agents.rule_judge_adapter import judge_case, load_rows
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
JUDGE_DIR = ROOT / "规则提取"
if str(JUDGE_DIR) not in sys.path:
    sys.path.insert(0, str(JUDGE_DIR))

from risk_judge import (  # noqa: E402
    CATEGORIES,
    FROZEN_PATH,
    SPEC_VERSION,
    judge_file,
    judge_snapshots,
    snapshots_for,
    spec_fingerprint,
    validate_snapshots,
)
from risk_detector_blind import detect as detect_from_evidence  # noqa: E402

PKG = ROOT.parent
SCHEMA_PATH = PKG / "schema" / "risk.schema.json"
FROZEN_META = JUDGE_DIR / "rules_eval" / "FROZEN_v1.json"


def load_rows(case_dir: str | Path) -> List[Dict[str, Any]]:
    p = Path(case_dir)
    if p.is_dir():
        p = p / "features.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8-sig").splitlines() if l.strip()]


def judge_case(case_dir: str | Path, **kw) -> List[Dict[str, Any]]:
    """调用冻结内核，返回逐帧 RiskSnapshot（官方 schema 形态）。"""
    return judge_file(case_dir, **kw)


def check_fingerprint() -> Dict[str, Any]:
    """核对判定内核与冻结表是否一致；不一致只告警，不阻断。"""
    info: Dict[str, Any] = {"spec_version": SPEC_VERSION, "frozen_path": str(FROZEN_PATH)}
    try:
        meta = json.loads(FROZEN_META.read_text(encoding="utf-8"))
        info["frozen_version"] = meta.get("spec_version")
        info["frozen_fingerprint"] = meta.get("spec_fingerprint")
        info["current_fingerprint"] = spec_fingerprint()
        info["consistent"] = (
            meta.get("spec_version") == SPEC_VERSION
            and meta.get("spec_fingerprint") == spec_fingerprint()
        )
    except Exception as exc:  # 冻结元数据缺失不应阻断判定
        info["consistent"] = None
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def validate_schema(snaps: List[Dict[str, Any]]) -> List[str]:
    """用官方 risk.schema.json 逐条校验。"""
    from src.common.schema_check import SchemaError, validate

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errs: List[str] = []
    for snap in snaps:
        try:
            validate(snap, schema)
        except SchemaError as exc:
            errs.append(f"{snap.get('case_id')}/{snap.get('seq')}: {exc}")
    return errs


def validate_all(snaps: List[Dict[str, Any]], rows: List[Dict[str, Any]]) -> List[str]:
    """契约校验（官方 schema）+ 搭档自带的 V1–V10 校验。"""
    return validate_schema(snaps) + validate_snapshots(snaps, rows)


# 金标里这两类从无「明确没有」，只有「有 / 待确认」；
# 内核只输出 present/absent，必须把 absent 还原为 uncertain，否则会把「没提到」显示成「没风险」。
ALWAYS_UNCERTAIN = ("budget", "decision_chain")

GAP_TEMPLATES = {
    "budget": ["预算额度", "审批层级", "上会/批复时间"],
    "decision_chain": ["最终决策人", "评审节点", "采购/法务参与情况"],
}


def normalize_snapshots(snaps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """状态语义归一化：budget / decision_chain 的 absent -> uncertain。

    只改语义，不改判定（present 集合不变），因此不影响官方评分。
    """
    out = []
    for snap in snaps:
        risks = snap.get("risks") or {}
        # 保持「非 absent 类别共用一个等级」的约定（模块五）
        shared_level = next((v.get("level") for v in risks.values() if v.get("status") == "present"), "medium")
        for cat in ALWAYS_UNCERTAIN:
            item = risks.get(cat)
            if not item or item.get("status") != "absent":
                continue
            item["status"] = "uncertain"
            item["level"] = shared_level
            item["claim"] = "未检出该项风险，但资料不足以排除，按待确认处理。"
            if not item.get("gaps"):
                item["gaps"] = list(GAP_TEMPLATES.get(cat, []))
        out.append(snap)
    return out



def judge_custom_risks(case_id: str, rows: List[dict]) -> List[dict]:
    """新商机使用已有的证据规则，证据定位到实际命中的变更。"""
    onset_evidence = {}
    for row in rows:
        seq = row["seq"]
        for change in row["changes"]:
            for category in detect_from_evidence([{"seq": seq, "changes": [change]}]):
                onset_evidence.setdefault(category, {
                    "seq": seq, "field": change["field"], "quote": change["evidence"],
                })

    onsets = {
        category: {"onset_seq": evidence["seq"], "field": evidence["field"]}
        for category, evidence in onset_evidence.items()
    }
    snapshots = normalize_snapshots(snapshots_for(case_id, rows, onsets))
    for snapshot in snapshots:
        for category, evidence in onset_evidence.items():
            if evidence["seq"] <= snapshot["seq"]:
                risk = snapshot["risks"][category]
                risk["claim"] = f"seq{evidence['seq']} 起识别到风险：{evidence['quote'][:40]}"
                risk["evidence"] = [evidence]
        snapshot["meta"] = {"judged": True, "judge_source": "custom_evidence_rules"}
    return snapshots


def write_jsonl(snaps: List[Dict[str, Any]], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for snap in snaps:
            fh.write(json.dumps(snap, ensure_ascii=False) + "\n")
    return out


__all__ = [
    "CATEGORIES",
    "PKG",
    "check_fingerprint",
    "judge_case",
    "judge_snapshots",
    "load_rows",
    "normalize_snapshots",
    "validate_all",
    "validate_schema",
    "write_jsonl",
]
