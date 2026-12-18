# -*- coding: utf-8 -*-
"""模块二：案例记忆（分区、索引、按帧上界检索、风险快照入库）。

三条硬约束：
- C1：所有查询必须带 seq 上界，无上界直接报错；
- C2：风险按帧版本化，读取时必须返回它属于哪一帧；
- C3：一个实例只服务一个案例，跨案例由 MemoryStore 隔离。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.memory.loader import ChangeItem, Frame

PERSON = re.compile(r"[\u4e00-\u9fa5]{1,3}工")
ORG = re.compile(r"[\u4e00-\u9fa5]{2,10}(?:部|中心|集团|公司|研究院|事业部|工厂|学院)")
PRODUCT = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,8}|[\u4e00-\u9fa5]{2,8}(?:平台|系统|助手|中台|库)")


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


@dataclass(frozen=True)
class EvidenceRef:
    seq: int
    field: str
    quote: str


@dataclass
class RiskRecord:
    case_id: str
    seq: int
    risk_type: str
    status: str
    level: str
    claim: str
    evidence: List[Dict[str, Any]]
    gaps: List[str]
    rule_version: str


@dataclass
class EntityRef:
    name: str
    kind: str  # person / org / product
    refs: List[Tuple[int, int]] = field(default_factory=list)  # (seq, idx)


class CaseMemory:
    """单案例记忆。实例即分区，天然跨案例隔离。"""

    def __init__(self, case_id: str) -> None:
        self.case_id = case_id
        self.frames: Dict[int, Frame] = {}
        self.risks: Dict[Tuple[int, str, str], RiskRecord] = {}
        self._quotes: Dict[str, List[Tuple[int, int]]] = {}
        self._entities: Dict[str, EntityRef] = {}
        self.issues: List[str] = []

    # ------------------------------------------------------------ 写入
    def ingest(self, frames: Iterable[Frame]) -> None:
        for frame in frames:
            if frame.case_id != self.case_id:
                raise ValueError(f"跨案例写入：{frame.case_id} -> {self.case_id}")
            self.frames[frame.seq] = frame
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        self._quotes.clear()
        self._entities.clear()
        for seq in sorted(self.frames):
            for item in self.frames[seq].changes:
                key = _norm(item.quote)
                if key:
                    self._quotes.setdefault(key, []).append((seq, item.idx))
                text = item.new_text + " " + item.quote
                for name in PERSON.findall(text):
                    self._add_entity(name, "person", seq, item.idx)
                for name in ORG.findall(text):
                    self._add_entity(name, "org", seq, item.idx)
                for name in PRODUCT.findall(text):
                    self._add_entity(name, "product", seq, item.idx)

    def _add_entity(self, name: str, kind: str, seq: int, idx: int) -> None:
        ent = self._entities.get(name)
        if ent is None:
            ent = EntityRef(name=name, kind=kind)
            self._entities[name] = ent
        if (seq, idx) not in ent.refs:
            ent.refs.append((seq, idx))

    def add_risks(self, snapshots: Iterable[Dict[str, Any]], rule_version: str) -> int:
        n = 0
        for snap in snapshots:
            seq = int(snap["seq"])
            for risk_type, obj in (snap.get("risks") or {}).items():
                self.risks[(seq, risk_type, rule_version)] = RiskRecord(
                    case_id=self.case_id,
                    seq=seq,
                    risk_type=risk_type,
                    status=obj.get("status", ""),
                    level=obj.get("level", ""),
                    claim=obj.get("claim", ""),
                    evidence=list(obj.get("evidence") or []),
                    gaps=list(obj.get("gaps") or []),
                    rule_version=rule_version,
                )
                n += 1
        return n

    # ------------------------------------------------------------ 读取
    def _require_seq(self, seq: Optional[int]) -> int:
        if seq is None:
            raise ValueError("查询必须带帧上界 seq（C1）")
        return int(seq)

    def frames_upto(self, seq: Optional[int]) -> List[Frame]:
        upper = self._require_seq(seq)
        return [self.frames[s] for s in sorted(self.frames) if s <= upper]

    def changes_upto(self, seq: Optional[int], group: Optional[str] = None, field_name: Optional[str] = None) -> List[ChangeItem]:
        out: List[ChangeItem] = []
        for frame in self.frames_upto(seq):
            for item in frame.changes:
                if group and item.group != group:
                    continue
                if field_name and item.field != field_name:
                    continue
                out.append(item)
        return out

    def evidence_pool(self, seq: Optional[int]) -> List[EvidenceRef]:
        upper = self._require_seq(seq)
        seen = set()
        out: List[EvidenceRef] = []
        for frame in self.frames_upto(upper):
            for item in frame.changes:
                key = (item.seq, item.field, _norm(item.quote))
                if not item.quote or key in seen:
                    continue
                seen.add(key)
                out.append(EvidenceRef(seq=item.seq, field=item.field, quote=item.quote))
        return out

    def quote_refs(self, quote: str) -> List[Tuple[int, int]]:
        return list(self._quotes.get(_norm(quote), []))

    def entities(self, kind: Optional[str] = None, seq: Optional[int] = None) -> List[EntityRef]:
        if seq is not None:
            upper = self._require_seq(seq)
            out = []
            for ent in self._entities.values():
                refs = [r for r in ent.refs if r[0] <= upper]
                if refs and (kind is None or ent.kind == kind):
                    out.append(EntityRef(name=ent.name, kind=ent.kind, refs=refs))
            return sorted(out, key=lambda e: -len(e.refs))
        return [e for e in self._entities.values() if kind is None or e.kind == kind]

    def risks_at(self, seq: Optional[int], rule_version: Optional[str] = None) -> Dict[str, RiskRecord]:
        upper = self._require_seq(seq)
        out: Dict[str, RiskRecord] = {}
        for (rseq, cat, ver), rec in self.risks.items():
            if rseq != upper:
                continue
            if rule_version and ver != rule_version:
                continue
            out[cat] = rec
        return out

    def risk_history(self, risk_type: str, rule_version: Optional[str] = None) -> List[RiskRecord]:
        items = [r for (s, c, v), r in self.risks.items()
                 if c == risk_type and (not rule_version or v == rule_version)]
        return sorted(items, key=lambda r: r.seq)

    # ------------------------------------------------------------ 档案
    def archive(self) -> Dict[str, Any]:
        seqs = sorted(self.frames)
        if not seqs:
            return {"case_id": self.case_id, "frames": 0}
        stages = []
        for s in seqs:
            st = self.frames[s].stage_after
            if not stages or stages[-1] != st:
                stages.append(st)
        return {
            "case_id": self.case_id,
            "frames": len(seqs),
            "date_start": self.frames[seqs[0]].date,
            "date_end": self.frames[seqs[-1]].date,
            "stages": stages,
            "entities": len(self._entities),
            "quotes": len(self._quotes),
            "issues": list(self.issues),
        }


class MemoryStore:
    """多案例记忆：按案例分区，跨案例只开放统计。"""

    def __init__(self) -> None:
        self.cases: Dict[str, CaseMemory] = {}

    def get(self, case_id: str) -> CaseMemory:
        if case_id not in self.cases:
            self.cases[case_id] = CaseMemory(case_id)
        return self.cases[case_id]

    def case_ids(self) -> List[str]:
        return sorted(self.cases)

    def stats(self) -> Dict[str, Any]:
        return {
            "cases": len(self.cases),
            "frames": sum(len(c.frames) for c in self.cases.values()),
            "changes": sum(len(f.changes) for c in self.cases.values() for f in c.frames.values()),
            "risks": sum(len(c.risks) for c in self.cases.values()),
        }
