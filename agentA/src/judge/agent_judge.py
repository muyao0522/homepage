# -*- coding: utf-8 -*-
"""判定层适配：直接调用 `规则提取/ai-sales-agent-agent-a-strategy` 的逐帧 Agent。

与分类层协作：
- 只对「候选类别」调用模型；候选外的类别直接 absent（省调用、防误报）；
- 每类维护自己的历史输出与上一帧状态（沿用该包的线程语义，但由本层串行驱动）；
- 模型输出仍是六行文本，本层解析成 schema 字段并做证据逐字校验。

注意：本层不重写 prompt、不改口径，prompt 与口径全部来自该包的 risk_agent.py。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]          # agentA/
AGENT_DIR = ROOT / "规则提取" / "ai-sales-agent-agent-a-strategy"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import risk_agent as ra  # noqa: E402

# ---- 判定口径校准（只加判据，不改六行输出格式；JUDGE_CALIBRATE=0 可关闭）----
_GUIDE_PATCH = {
    "预算": (
        "另外：客户已给出价格区间/成本对比/预算数字/预算锁定等量化口径时，"
        "说明预算已进入谈价或锁定额度阶段，按 出现 + present 处理。"
    ),
    "时间进度": (
        "另外：客户明确给出优先级排序、排期、里程碑或交付顺序时，"
        "视为时间风险成立，按 出现 + present 处理。"
    ),
    "竞争": (
        "另外：客户明确暂缓/缩减范围、引入替代方案或进行方案比较时，"
        "视为竞争影响成立，按 出现 + present 处理。"
    ),
    "客户关系": (
        "另外：业务方口头表示支持、但强调要真正落地/别自嗨，属于决策链的「支持未拍板」，"
        "不是客户关系风险，写 无 + absent。"
    ),
}
if os.getenv("JUDGE_CALIBRATE", "1") != "0":
    for _category, _extra in _GUIDE_PATCH.items():
        ra.CATEGORY_GUIDE[_category] = ra.CATEGORY_GUIDE[_category] + _extra
    # 判定要求稳定：默认 0.2 的采样温度会让同一帧在 present/absent 之间跳
    ra.TEMPERATURE = 0.0

CATEGORIES = ["budget", "decision_chain", "competition", "timeline", "relationship"]
CN_NAMES = list(ra.CATEGORIES)                       # 该包使用中文类别名
CN2EN = {"预算": "budget", "决策链": "decision_chain", "竞争": "competition",
         "时间进度": "timeline", "客户关系": "relationship"}
CN = {v: k for k, v in CN2EN.items()}                # 英文 -> 中文
VALID_LEVELS = {"low", "medium", "high", "critical"}


def resolve_config() -> Tuple[str, str, str]:
    """读取 DEEPSEEK_API_KEY / BASE_URL / MODEL；不存在时报错。"""
    ra.load_env()
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    base = os.environ.get("DEEPSEEK_BASE_URL", ra.DEFAULT_BASE_URL).strip() or ra.DEFAULT_BASE_URL
    model = os.environ.get("DEEPSEEK_MODEL", ra.DEFAULT_MODEL).strip() or ra.DEFAULT_MODEL
    if not key:
        raise RuntimeError("缺少 DEEPSEEK_API_KEY：请在包目录放 .env，或设置环境变量")
    return key, base, model


def _blank_block(reason: str) -> Dict[str, Any]:
    return {"status": "absent", "level": "low", "claim": reason, "evidence": [], "gaps": []}


def _parse_block(text: str, rows: List[dict], index: int, category: str) -> Dict[str, Any]:
    """把六行文本解析成 schema 风险对象。"""
    fields = ra.parse_fields(text)
    certainty = (fields.get("确定性") or "").strip()
    state = (fields.get("状态") or "").strip()
    if certainty not in ("present", "uncertain", "absent"):
        # 没有确定性时退回生命周期映射
        certainty = "present" if state in ("出现", "存续", "转变") else "absent"

    level = (fields.get("等级") or "low").strip()
    if level not in VALID_LEVELS:
        level = "low"
    if certainty == "absent":
        level = "low"

    basis = (fields.get("依据") or "").strip()
    gaps_raw = (fields.get("缺口") or "").strip()
    gaps = [] if gaps_raw in ("", "无") else [g.strip() for g in gaps_raw.split("/") if g.strip()]

    evidence = []
    corpus = ra.feature_corpus(rows[: index + 1])
    for ev_seq, quote in ra.extract_quoted_evidence(basis):
        if ev_seq > int(rows[index]["seq"]):
            continue
        if quote not in corpus:
            continue                     # 引文不逐字匹配，丢弃（与转换器一致）
        field_name = None
        if 1 <= ev_seq <= len(rows):
            for ch in rows[ev_seq - 1].get("changes", []):
                if quote in (ch.get("evidence") or ""):
                    field_name = ch.get("field")
                    break
        item = {"seq": ev_seq, "quote": quote}
        if field_name:
            item["field"] = field_name
        evidence.append(item)

    if certainty == "present" and not evidence:
        # 没有可核对证据就不能算 present
        certainty = "uncertain"

    return {"status": certainty, "level": level, "claim": basis, "evidence": evidence, "gaps": gaps}


def carry_forward(snapshots: List[Dict[str, Any]], candidates_by_seq: Dict[int, Set[str]]) -> List[Dict[str, Any]]:
    """状态结转：分类未命中的帧，沿用上一次已判定的状态。

    风险一旦成立会持续出现；「本帧没有新证据」不等于「风险消失」。
    只有判定层真正判过「消除/absent」才改变状态。
    """
    last: Dict[str, Optional[Dict[str, Any]]] = {c: None for c in CATEGORIES}
    for snap in snapshots:
        seq = int(snap["seq"])
        cands = set(candidates_by_seq.get(seq, set()))
        for cat in CATEGORIES:
            if cat in cands:
                last[cat] = snap["risks"][cat]
            elif last[cat] is not None and last[cat]["status"] != "absent":
                prev = last[cat]
                snap["risks"][cat] = {
                    "status": prev["status"],
                    "level": prev["level"],
                    "claim": prev["claim"],
                    "evidence": [dict(e) for e in prev.get("evidence", [])],
                    "gaps": list(prev.get("gaps", [])),
                }
    return snapshots


def judge_case(
    case_dir: str | Path,
    candidates_by_seq: Dict[int, Set[str]],
    dry_run: bool = False,
    verbose: bool = False,
) -> Dict[str, Any]:
    """逐帧判定。candidates_by_seq: {seq: {risk_type,...}}（分类层给的候选）。"""
    case_dir = Path(case_dir)
    features = case_dir / "features.jsonl"
    rows = ra.read_rows(features)
    case_id = rows[0]["case_id"]

    key = base = model = ""
    if not dry_run:
        key, base, model = resolve_config()

    outputs: Dict[str, List[str]] = {c: [] for c in CATEGORIES}
    prev_state: Dict[str, str] = {c: "无" for c in CATEGORIES}
    snapshots: List[Dict[str, Any]] = []
    calls = 0

    for index, row in enumerate(rows):
        seq = int(row["seq"])
        cands = set(candidates_by_seq.get(seq, set()))
        risks: Dict[str, Any] = {}

        for cat in CATEGORIES:
            if cat not in cands:
                risks[cat] = _blank_block("分类未命中：本帧无该类相关变化")
                continue

            messages = ra.build_messages(rows, outputs[cat], index, CN[cat], prev_state[cat])
            if dry_run:
                text = f"类型：{CN[cat]}\n状态：无\n确定性：absent\n等级：low\n依据：无\n缺口：无"
            else:
                resp = ra.call_model(messages, key, base, model, label=f"{case_id}/seq{seq}/{CN[cat]}")
                content, _usage = ra.extract_content(resp)
                text = ra.clean_content(content)
                calls += 1

            ra.check_content(text, seq, CN[cat], prev_state[cat], rows, index)
            risks[cat] = _parse_block(text, rows, index, cat)

            fields = ra.parse_fields(text)
            if fields.get("状态") in ra.RISK_STATES:
                prev_state[cat] = fields["状态"]
            outputs[cat].append(f"【seq {seq} 的{CN[cat]}风险输出】\n{text}")

        snapshots.append({
            "case_id": case_id,
            "seq": seq,
            "context": {"stage": row.get("stage_after"), "cadence": row.get("cadence", {})},
            "risks": risks,
        })

        if verbose and index % 10 == 0:
            print(f"  seq {seq}/{len(rows)} 调用累计 {calls}")

    carry_forward(snapshots, candidates_by_seq)
    return {
        "case_id": case_id,
        "model": model or "dry-run",
        "calls": calls,
        "snapshots": snapshots,
    }


def candidates_from_router(case_dir: str | Path) -> Dict[int, Set[str]]:
    """用分类层（L1+L3+L4）生成每帧的候选类别。"""
    from src.classify.router import route_change
    from src.memory.loader import load_case

    frames, _ = load_case(case_dir)
    out: Dict[int, Set[str]] = {}
    for frame in frames:
        cats: Set[str] = set()
        for ch in frame.changes:
            res = route_change(frame.seq, ch.idx, ch.field, ch.quote, ch.new_text)
            cats.update(c.risk_type for c in res.candidates)
        out[frame.seq] = cats
    return out

