# -*- coding: utf-8 -*-
"""服务层：把记忆与判定内核封装成前端可调用的业务能力。

- 加载内置 8 个案例，并支持用数据库编号（custom_db_）注册新商机；
- 查询一律带帧上界；
- 内置案例的追加帧是「内存叠加」，用冻结起点延展状态；
- 自建商机默认走 llm（hybrid 候选 + risk_core 逐帧判定），无 Key 时回退 blind。
"""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.agents.rule_judge_adapter import (
    CATEGORIES,
    judge_custom_risks,
    judge_snapshots,
    load_rows,
    normalize_snapshots,
)
from src.memory.case_memory import CaseMemory
from src.memory.loader import Frame, frames_from_rows, load_case


def _judge_mode() -> str:
    """判定模式：有 API Key 时默认 llm（hybrid + risk_core）；否则 blind。"""
    explicit = (os.getenv("JUDGE_MODE") or "").strip().lower()
    if explicit:
        return explicit
    return "llm" if os.getenv("DEEPSEEK_API_KEY", "").strip() else "blind"


class ApiError(Exception):
    def __init__(self, code: str, status: int, message: str, details: Optional[dict] = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message
        self.details = details or {}


@dataclass
class CaseState:
    case_id: str
    dir: Optional[Path]          # 内置案例有目录；数据库注册的 custom_db_ 商机为 None
    rows: List[Dict[str, Any]]
    frames: List[Frame]
    memory: CaseMemory
    snapshots: List[Dict[str, Any]] = field(default_factory=list)


class RiskService:
    def __init__(self, split_dirs: Optional[List[Path]] = None) -> None:
        self.cases: Dict[str, CaseState] = {}
        self._locks: Dict[str, threading.Lock] = {}
        self._load(split_dirs or [])

    # ------------------------------------------------------------ 加载
    def _load(self, split_dirs: List[Path]) -> None:
        for split in split_dirs:
            for case_dir in sorted(Path(split).glob("case_*")):
                self._add_case(case_dir)

    def _add_case(self, case_dir: Path) -> None:
        frames, _ = load_case(case_dir)
        if not frames:
            return
        case_id = frames[0].case_id
        rows = load_rows(case_dir)
        memory = CaseMemory(case_id)
        memory.ingest(frames)
        # 快照不在加载期生成：首次查询时真实跑 risk_core（见 _ensure_snapshots）
        self.cases[case_id] = CaseState(case_id, case_dir, rows, frames, memory, [])

    def _ensure_snapshots(self, st: CaseState) -> None:
        """按需真实运行判定；同一案例只跑一次（进程内缓存）。"""
        if st.snapshots:
            return
        lock = self._locks.setdefault(st.case_id, threading.Lock())
        with lock:
            if st.snapshots:
                return
            version = "blind_v1"
            snaps: Optional[List[Dict[str, Any]]] = None
            if _judge_mode() == "llm":
                try:
                    from src.risk_core.agent_judge import (
                        candidates_for_case,
                        judge_case as risk_core_judge,
                    )
                    result = risk_core_judge(st.dir, candidates_for_case(st.dir))
                    snaps = normalize_snapshots(result["snapshots"])
                    version = "risk_core_v1"
                except Exception as exc:  # 运行失败才退回盲判，避免接口 500
                    import sys
                    print(f"[warn] risk_core 判定失败，回退 blind：{exc}", file=sys.stderr)
                    snaps = None
            if snaps is None:
                snaps = normalize_snapshots(judge_snapshots(st.rows, case_id=st.case_id))
            st.snapshots = snaps
            st.memory.add_risks(snaps, version)

    # ------------------------------------------------------------ 查询
    def _state(self, case_id: str) -> CaseState:
        st = self.cases.get(case_id)
        if st is None:
            raise ApiError("CASE_NOT_FOUND", 404, f"案例不存在：{case_id}")
        return st

    def drop_case(self, case_id: str) -> Dict[str, Any]:
        """从内存移除案例；编辑/删除后重建分析前调用，避免用旧历史判定。"""
        st = self.cases.pop(case_id, None)
        if st is None:
            raise ApiError("CASE_NOT_FOUND", 404, f"案例不存在：{case_id}")
        return {"case_id": case_id}

    def health(self) -> Dict[str, Any]:
        from src.agents.rule_judge_adapter import check_fingerprint

        fp = check_fingerprint()
        judged = sum(1 for st in self.cases.values() if st.snapshots)
        return {
            "status": "ok",
            "rule_version": "risk_core_v1" if _judge_mode() == "llm" else fp.get("spec_version"),
            "judge_mode": _judge_mode(),
            "cases_judged": judged,
            "frozen_consistent": fp.get("consistent"),
            "cases_loaded": len(self.cases),
        }

    def list_cases(self) -> List[Dict[str, Any]]:
        out = []
        for st in self.cases.values():
            item: Dict[str, Any] = {
                "case_id": st.case_id,
                "frames": len(st.frames),
                "date_start": st.frames[0].date,
                "date_end": st.frames[-1].date,
                "stages": st.memory.archive().get("stages", []),
                "latest_seq": st.frames[-1].seq,
            }
            if st.snapshots:
                latest = st.snapshots[-1]
                item["risk_summary"] = {
                    c: latest["risks"].get(c, {}).get("status") for c in CATEGORIES
                }
            out.append(item)
        return out

    def get_case(self, case_id: str) -> Dict[str, Any]:
        st = self._state(case_id)
        archive = st.memory.archive()
        archive["latest_seq"] = st.frames[-1].seq
        return archive

    def snapshot(self, case_id: str, seq: Optional[int] = None) -> Dict[str, Any]:
        st = self._state(case_id)
        self._ensure_snapshots(st)
        if not st.snapshots:
            raise ApiError("JUDGE_UNAVAILABLE", 503, "该案例没有判定结果")
        if seq is None:
            snap = st.snapshots[-1]
        else:
            snap = next((s for s in st.snapshots if int(s["seq"]) == int(seq)), None)
            if snap is None:
                raise ApiError("SEQ_OUT_OF_RANGE", 400, f"帧号不存在：{seq}")
        return snap

    def risk_history(self, case_id: str, risk_type: str, upto_seq: Optional[int] = None) -> Dict[str, Any]:
        st = self._state(case_id)
        self._ensure_snapshots(st)
        if risk_type not in CATEGORIES:
            raise ApiError("INVALID_FRAME", 422, f"非法风险类型：{risk_type}", {"allowed": CATEGORIES})
        upper = self._upper(st, upto_seq)
        timeline = []
        onset = None
        last_status = None
        for snap in st.snapshots:
            seq = int(snap["seq"])
            if seq > upper:
                break
            item = snap["risks"][risk_type]
            if onset is None and item["status"] == "present":
                onset = seq
            if item["status"] != last_status:
                timeline.append({"seq": seq, "status": item["status"], "level": item["level"]})
                last_status = item["status"]
        return {
            "case_id": case_id,
            "risk_type": risk_type,
            "onset_seq": onset,
            "current_status": next((s["risks"][risk_type]["status"] for s in reversed(st.snapshots) if int(s["seq"]) == upper), None),
            "upto_seq": upper,
            "timeline": timeline,
        }

    def evidence(self, case_id: str, upto_seq: Optional[int], group: Optional[str] = None,
                 q: Optional[str] = None) -> Dict[str, Any]:
        st = self._state(case_id)
        self._ensure_snapshots(st)
        upper = self._upper(st, upto_seq, required=True)
        items = [
            {"seq": e.seq, "field": e.field, "quote": e.quote}
            for e in st.memory.evidence_pool(upper)
            if (not group or e.field.split(".")[0] == group) and (not q or q in e.quote)
        ]
        return {"case_id": case_id, "upto_seq": upper, "count": len(items), "items": items}

    def entities(self, case_id: str, upto_seq: Optional[int], kind: Optional[str] = None) -> Dict[str, Any]:
        st = self._state(case_id)
        self._ensure_snapshots(st)
        upper = self._upper(st, upto_seq)
        items = [
            {"name": e.name, "kind": e.kind, "refs": [{"seq": s, "idx": i} for s, i in e.refs]}
            for e in st.memory.entities(kind=kind, seq=upper)
        ]
        return {"case_id": case_id, "upto_seq": upper, "items": items}

    def frames(self, case_id: str, upto_seq: Optional[int], group: Optional[str] = None) -> Dict[str, Any]:
        st = self._state(case_id)
        upper = self._upper(st, upto_seq)
        out = []
        for frame in st.memory.frames_upto(upper):
            changes = [
                {
                    "idx": c.idx, "field": c.field, "group": c.group, "subfield": c.subfield,
                    "label": c.label, "old": c.old_raw, "old_text": c.old_text,
                    "new": c.new_raw, "new_text": c.new_text, "new_type": c.new_type, "quote": c.quote,
                }
                for c in frame.changes
                if not group or c.group == group
            ]
            if group and not changes:
                continue
            out.append({
                "seq": frame.seq, "after_visit": frame.after_visit, "date": frame.date,
                "stage_after": frame.stage_after, "no_change": frame.no_change, "changes": changes,
            })
        return {"case_id": case_id, "upto_seq": upper, "frames": out}

    def export(self, case_id: str) -> str:
        st = self._state(case_id)
        self._ensure_snapshots(st)
        return "\n".join(json.dumps(s, ensure_ascii=False) for s in st.snapshots) + "\n"

    # ------------------------------------------------------------ 新建（数据库注册）
    def _llm_snapshot(self, case_id: str, rows: List[dict], index: int, prev_risks: Dict[str, Any]) -> Dict[str, Any]:
        """用分类 + 逐帧 LLM 判定生成一帧快照；失败回退到盲判。"""
        row = rows[index]
        meta: Dict[str, Any] = {"judged": True, "judge_source": "llm_frame"}
        try:
            from src.judge.custom_judge import judge_frame_llm

            risks = judge_frame_llm(case_id, rows, index, prev_risks)
        except Exception as exc:  # noqa: BLE001
            risks = judge_custom_risks(case_id, [row])[-1]["risks"]
            meta = {"judged": True, "judge_source": "blind_fallback", "fallback_reason": str(exc)[:160]}
        return {
            "case_id": case_id,
            "seq": int(row["seq"]),
            "context": {"stage": row.get("stage_after"), "cadence": row.get("cadence", {})},
            "risks": risks,
            "meta": meta,
        }

    def create_case(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """注册一个数据层新建的商机（custom_db_），并返回首条跟进的风险快照。

        与内置案例不同，自建商机没有冻结表可依，逐条用证据规则判定（judge_custom_risks）。
        """
        if not isinstance(payload, dict):
            raise ApiError("INVALID_FRAME", 422, "请求必须是对象")
        case_id, row = payload.get("case_id"), payload.get("first_visit")
        if not isinstance(case_id, str) or not re.fullmatch(r"custom_db_[A-Za-z0-9_-]{1,80}", case_id):
            raise ApiError("INVALID_CASE_ID", 422, "请提供数据库中已保存的 custom_db_ 商机编号")
        if not isinstance(row, dict) or row.get("case_id") != case_id:
            raise ApiError("INVALID_FRAME", 422, "首条跟进的 case_id 必须与商机编号一致")
        self._validate_frame(row)
        if (type(row["seq"]) is not int or row["seq"] != 1
                or type(row["after_visit"]) is not int or row["after_visit"] != 1):
            raise ApiError("INVALID_FRAME", 422, "新商机必须从第 1 条跟进开始")
        if not isinstance(row["stage_after"], str) or not isinstance(row.get("cadence", {}), dict):
            raise ApiError("INVALID_FRAME", 422, "首条跟进的阶段或跟进节奏格式无效")

        existing = self.cases.get(case_id)
        if existing is not None:
            if existing.dir is not None or existing.rows[0] != row:
                raise ApiError("CASE_CONFLICT", 409, "同一编号已经保存了不同的首条跟进")
            return existing.snapshots[0]

        frames, _ = frames_from_rows([row])
        if _judge_mode() == "llm":
            snapshots = normalize_snapshots([self._llm_snapshot(case_id, [row], 0, {})])
        else:
            snapshots = judge_custom_risks(case_id, [row])
        memory = CaseMemory(case_id)
        memory.ingest(frames)
        memory.add_risks(snapshots, "custom_evidence_rules")
        self.cases[case_id] = CaseState(case_id, None, [row], frames, memory, snapshots)
        return snapshots[0]

    # ------------------------------------------------------------ 追加
    def append_frame(self, case_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        st = self._state(case_id)
        self._validate_frame(payload)
        seq = int(payload["seq"])
        max_seq = int(st.rows[-1]["seq"])
        if seq <= max_seq:
            raise ApiError("SEQ_CONFLICT", 409, f"帧号必须大于当前最大值 {max_seq}", {"max_seq": max_seq})

        row = dict(payload)
        row["case_id"] = case_id
        rows_ext = st.rows + [row]
        is_custom = st.dir is None
        if is_custom and seq != max_seq + 1:
            raise ApiError("SEQ_CONFLICT", 409, "自建商机必须按顺序追加拜访")

        if is_custom and _judge_mode() == "llm":
            prev_risks = st.snapshots[-1]["risks"] if st.snapshots else {}
            snaps = normalize_snapshots(
                st.snapshots + [self._llm_snapshot(case_id, rows_ext, len(rows_ext) - 1, prev_risks)]
            )
        elif is_custom:
            snaps = judge_custom_risks(case_id, rows_ext)
        else:
            snaps = normalize_snapshots(judge_snapshots(rows_ext, case_id=case_id))

        st.rows = rows_ext
        frames_ext, _ = frames_from_rows(rows_ext)
        st.frames = frames_ext
        st.memory = CaseMemory(case_id)
        st.memory.ingest(frames_ext)
        st.memory.add_risks(snaps, "custom_evidence_rules" if is_custom else "risk_judge_v1")
        st.snapshots = snaps

        snap = snaps[-1]
        if is_custom:
            return snap
        return {
            **snap,
            "meta": {
                "rule_version": "risk_judge_v1",
                "judged": True,
                "judge_source": "frozen+overlay",
                "note": "内置案例追加帧只延展已有风险状态，不产生新的风险起点",
                "validation_errors": [],
            },
        }

    def _validate_frame(self, payload: Dict[str, Any]) -> None:
        req = ["seq", "after_visit", "date", "stage_before", "stage_after", "changes"]
        missing = [k for k in req if k not in payload]
        if missing:
            raise ApiError("INVALID_FRAME", 422, "缺少必填字段", {"missing": missing})
        if not isinstance(payload["changes"], list):
            raise ApiError("INVALID_FRAME", 422, "changes 必须是数组", {"field": "changes"})
        for i, ch in enumerate(payload["changes"], start=1):
            if not isinstance(ch, dict) or not isinstance(ch.get("evidence"), str) or not ch.get("evidence"):
                raise ApiError("INVALID_FRAME", 422, f"第 {i} 条变化缺少原文", {"field": f"changes[{i}].evidence"})

    def _upper(self, st: CaseState, upto_seq: Optional[int], required: bool = False) -> int:
        if upto_seq is None:
            if required:
                raise ApiError("MISSING_UPPER_BOUND", 400, "该查询必须带 upto_seq")
            return int(st.rows[-1]["seq"])
        upper = int(upto_seq)
        if upper < 1 or upper > int(st.rows[-1]["seq"]):
            raise ApiError("SEQ_OUT_OF_RANGE", 400, f"帧号超出范围：{upper}")
        return upper


