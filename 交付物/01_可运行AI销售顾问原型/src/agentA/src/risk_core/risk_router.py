# -*- coding: utf-8 -*-
"""风险分类：L1 字段路由 + 关键词，L3 排除层，L4 跨类仲裁。

不做判定。输出的是「候选类 + 反证信号 + 排除原因」，交给判定层。
设计见 agentA/docs/09_风险分类分层设计.md。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

RISK_TYPES = ["budget", "decision_chain", "competition", "timeline", "relationship"]
CN = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争",
      "timeline": "时间进度", "relationship": "客户关系"}

# 主类优先级：人决定钱，钱决定其他
PRIORITY = {"decision_chain": 0, "budget": 1, "competition": 2, "timeline": 3, "relationship": 4}
SOURCE_RANK = {"field_strong": 3, "keyword": 2, "semantic": 1, "field_weak": 1}

# ---- L1 强路由：字段前缀直接定性 -----------------------------------------
STRONG_PREFIX = {
    "budget": ["budget"],
    "competition": ["competition"],
    "timeline": ["timeline"],
    "relationship": ["attitudes", "support", "contact", "exec_focus"],
}

# ---- L1 弱路由：多候选，交给仲裁 -----------------------------------------
WEAK_PREFIX = {
    "decision": ["decision_chain"],
    "stakeholders": ["decision_chain", "relationship"],
    "priority": ["timeline"],
    "procurement": ["decision_chain", "budget"],
    "contract": ["budget", "decision_chain"],
    "exec_review": ["decision_chain", "relationship"],
    "exec_accept": ["decision_chain", "relationship"],
}

# ---- L3 背景：不进五类 ----------------------------------------------------
BACKGROUND_PREFIX = {
    "verification", "acceptance", "integration", "integration_points",
    "solution", "functions", "applications", "success_metrics",
    "requirements", "exclusions", "delivery", "expansion",
}

# ---- 关键词：补充与反证 ----------------------------------------------------
RISK_PATTERNS: Dict[str, List[str]] = {
    "budget": [r"预算.{0,6}(冻结|被砍|削减|砍掉)", r"跨年", r"重新立项", r"预算.{0,6}(未批|没批|没批下来)", r"超预算"],
    "decision_chain": [r"(采购|财务|法务|领导|决策人).{0,8}(没|未|尚未).{0,6}(接触|见|确认|排期)",
                       r"评审.{0,6}(未|没).{0,4}排期", r"只.{0,4}接触.{0,4}执行", r"关键决策人.{0,6}(未|没)确认"],
    "competition": [r"竞品.{0,8}(试用|测试|POC|比价|接触|介入)", r"比价", r"自研", r"开源.{0,4}自建"],
    "timeline": [r"里程碑.{0,6}(后移|推迟|延期)", r"会议.{0,6}(取消|推迟)", r"范围.{0,6}(扩大|变大)", r"节点.{0,6}(推迟|延期)"],
    "relationship": [r"调岗", r"离职", r"换人", r"(回避|不见|推脱)", r"响应.{0,4}(变慢|慢)"],
}
COUNTER_PATTERNS: Dict[str, List[str]] = {
    "budget": [r"已批复", r"批复文号", r"预算.{0,4}已批", r"已完成立项", r"预算已下达"],
    "decision_chain": [r"决策人.{0,4}已确认", r"评审.{0,4}已排期", r"授权.{0,4}书面"],
    "competition": [r"竞品.{0,4}出局", r"已选定我方", r"客户.{0,4}选定我们"],
    "timeline": [r"节点.{0,4}已调整", r"前置条件.{0,4}完成"],
    "relationship": [r"恢复推进", r"新任负责人.{0,4}支持", r"明确支持"],
}


@dataclass
class Candidate:
    risk_type: str
    source: str
    score: float


@dataclass
class RouteResult:
    seq: int
    change_idx: int
    field: str
    quote: str
    candidates: List[Candidate] = field(default_factory=list)
    counters: List[str] = field(default_factory=list)
    primary: Optional[str] = None
    secondary: List[str] = field(default_factory=list)
    excluded: Optional[Dict[str, Any]] = None
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq, "change_idx": self.change_idx, "field": self.field, "quote": self.quote,
            "candidates": [{"risk_type": c.risk_type, "source": c.source, "score": round(c.score, 3)} for c in self.candidates],
            "counters": self.counters, "primary": self.primary, "secondary": self.secondary,
            "excluded": self.excluded, "note": self.note,
        }

    def risk_types(self) -> List[str]:
        return sorted({c.risk_type for c in self.candidates}, key=lambda x: PRIORITY.get(x, 9))


def _hit(text: str, patterns: List[str]) -> bool:
    return any(re.search(p, text) for p in patterns)


def route_change(seq: int, idx: int, field_name: str, quote: str, new_text: str = "",
                 semantic: Optional[List[Tuple[str, float]]] = None) -> RouteResult:
    """对一条变化项做分类路由（不判定风险是否成立）。"""
    prefix = (field_name or "").split(".")[0]
    text = f"{quote} {new_text}"
    out = RouteResult(seq=seq, change_idx=idx, field=field_name, quote=quote)

    # 反证信号：先记下，即使被排除也要保留（用于解除）
    for cat, pats in COUNTER_PATTERNS.items():
        if _hit(text, pats):
            out.counters.append(cat)

    # L3 排除层：背景类直接出局，优先级最高
    if prefix in BACKGROUND_PREFIX:
        out.excluded = {"reason": "background", "prefix": prefix}
        return out

    # L1 强路由
    for cat, prefixes in STRONG_PREFIX.items():
        if prefix in prefixes:
            out.candidates.append(Candidate(cat, "field_strong", 1.0))

    # L1 弱路由
    weak_cats = WEAK_PREFIX.get(prefix, [])
    for cat in weak_cats:
        out.candidates.append(Candidate(cat, "field_weak", 0.6))

    # L1 关键词补充（对强/弱路由都生效）
    for cat, pats in RISK_PATTERNS.items():
        if _hit(text, pats) and not any(c.risk_type == cat for c in out.candidates):
            out.candidates.append(Candidate(cat, "keyword", 0.75))

    # L2 语义：只在弱路由或没有候选时启用
    if semantic and (weak_cats or not out.candidates):
        for cat, score in semantic:
            if not any(c.risk_type == cat for c in out.candidates):
                out.candidates.append(Candidate(cat, "semantic", float(score)))

    if out.excluded is None and not out.candidates:
        out.note = "unrouted"
    return arbitrate(out)


def arbitrate(out: RouteResult) -> RouteResult:
    """L4：定主类/次类。强路由 > 关键词 > 语义；同分按 PRIORITY。"""
    if not out.candidates:
        return out
    # 同一类保留最高来源
    best: Dict[str, Candidate] = {}
    for c in out.candidates:
        cur = best.get(c.risk_type)
        if cur is None or SOURCE_RANK.get(c.source, 0) > SOURCE_RANK.get(cur.source, 0):
            best[c.risk_type] = c
    ordered = sorted(best.values(), key=lambda c: (-SOURCE_RANK.get(c.source, 0), PRIORITY.get(c.risk_type, 9)))
    out.candidates = ordered
    out.primary = ordered[0].risk_type
    out.secondary = [c.risk_type for c in ordered[1:]]
    if out.secondary:
        out.note = f"{CN.get(out.primary, out.primary)}为主，" + "、".join(CN.get(c, c) for c in out.secondary) + "为次"
    return out


def route_changes(changes: List[Any], seq: int, semantic_fn=None) -> List[RouteResult]:
    """对一帧的全部变化项做路由。changes 需带 idx/field/quote/new_text。"""
    results = []
    for ch in changes:
        sem = semantic_fn(ch.quote) if semantic_fn else None
        results.append(route_change(seq, ch.idx, ch.field, ch.quote, ch.new_text, sem))
    return results
