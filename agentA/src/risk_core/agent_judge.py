# -*- coding: utf-8 -*-
"""判定层适配：直接调用 `src/risk_core` 的逐帧 Agent。

与分类层协作（默认 hybrid，兼顾调用量与召回）：
- decision_chain / budget 始终判定，避免分类器漏掉高价值风险；
- competition / timeline / relationship 只判候选类别；
- JUDGE_CANDIDATE_MODE=full 五类全判；=router 严格只判候选；
- 非候选帧沿用上一次状态，保证风险生命周期连续。

注意：prompt、状态机、六行格式仍来自 risk_core 的 risk_agent.py。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from src.risk_core import risk_agent as ra  # noqa: E402
from src.risk_core import risk_router  # noqa: E402
from src.risk_core.format import _infer_field  # noqa: E402
from src.risk_core.format import normalize_snapshots as normalize_format  # noqa: E402
from src.risk_core.level_rule import apply_frame_levels  # noqa: E402

VALID_CERTAINTY = ("present", "uncertain", "absent")
REQUIRED_BLOCK_FIELDS = ("类型", "状态", "确定性", "等级", "依据", "缺口")
# 关系类 present 必须由关键人本身的变化支撑；contact.response 只是过程信号
RELATIONSHIP_STRONG_FIELDS = ("attitudes", "support", "exec_focus", "exec_review", "exec_accept")
RELATIONSHIP_CHANGE_KEYWORDS = ("调岗", "离职", "被替换", "换人", "回避", "不落地", "观望", "不再负责", "冷淡")
# 时间类 present 必须有实际发生的计划变动；里程碑清单/周期估算不算
TIMELINE_CHANGE_KEYWORDS = ("改期", "取消", "推迟", "后移", "延期", "延误", "压缩", "滞后", "拖期")
# 且证据必须来自计划类字段；exec_focus 里的“会议取消”属于人事/关系信号
TIMELINE_STRONG_PREFIXES = ("timeline", "contact")
# 风险维持：一旦 present，只有“状态=消除 + 反证原文”才允许降级
COUNTER_EVIDENCE_KEYWORDS = (
    "已批复", "已批", "已确认", "已排期", "已签约", "已立项",
    "已选定", "已出局", "已恢复", "已达成", "已通过", "已到账",
)

# ---- 判定口径校准（默认关闭；JUDGE_CALIBRATE=1 启用）----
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
if os.getenv("JUDGE_CALIBRATE", "0") == "1":
    for _category, _extra in _GUIDE_PATCH.items():
        ra.CATEGORY_GUIDE[_category] = ra.CATEGORY_GUIDE[_category] + _extra

# 判定稳定：默认 0 温度，减少 present/uncertain 边界抖动
ra.TEMPERATURE = float(os.getenv("JUDGE_TEMPERATURE", "0.0"))

CATEGORIES = ["budget", "decision_chain", "competition", "timeline", "relationship"]
# hybrid 模式始终判定的三类：分类器最容易漏、且错过后整段 recall 消失
HYBRID_CORE = ("decision_chain", "budget", "timeline")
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


def _parse_block(
    text: str,
    rows: List[dict],
    index: int,
    category: str,
    audit: Counter | None = None,
) -> Dict[str, Any]:
    """把六行文本解析成 schema 风险对象。

    与模型输出的「确定性」不等同于直接信任：先做大小写归一、非法值回退，
    再按 STATE_CERTAINTY 校验「状态 × 确定性」组合，矛盾时按语义修正。
    """
    stats = audit if audit is not None else Counter()
    fields = ra.parse_fields(text)

    for label in REQUIRED_BLOCK_FIELDS:
        if not (fields.get(label) or "").strip():
            stats["missing_field"] += 1

    raw_certainty = (fields.get("确定性") or "").strip()
    certainty = raw_certainty.lower()
    state = (fields.get("状态") or "").strip()

    if certainty not in VALID_CERTAINTY:
        # 非法值（含大小写/中文）先退回生命周期映射
        certainty = "present" if state in ("出现", "存续", "转变") else "absent"
        stats["certainty_fallback"] += 1

    allowed = ra.STATE_CERTAINTY.get(state)
    if allowed is not None and certainty not in allowed:
        # 组合矛盾：消除 -> absent；其余（无/出现/存续/转变）-> uncertain
        certainty = "absent" if state == "消除" else "uncertain"
        stats["combo_fixed"] += 1

    type_value = (fields.get("类型") or "").strip()
    if type_value and category not in type_value and CN.get(category, "") not in type_value:
        stats["type_mismatch"] += 1

    level = (fields.get("等级") or "low").strip().lower()
    if level not in VALID_LEVELS:
        level = "low"
        stats["invalid_level"] += 1
    if certainty == "absent":
        level = "low"

    basis = (fields.get("依据") or "").strip()
    gaps_raw = (fields.get("缺口") or "").strip()
    gaps = [] if gaps_raw in ("", "无") else [g.strip() for g in gaps_raw.split("/") if g.strip()]

    evidence = []
    corpus = ra.feature_corpus(rows[: index + 1])
    for ev_seq, quote in ra.extract_quoted_evidence(basis):
        if ev_seq > int(rows[index]["seq"]):
            stats["future_evidence"] += 1
            continue
        if quote not in corpus:
            stats["quote_mismatch"] += 1
            continue
        # 与 format.py 共用同一套字段反查（evidence/new/old/label/new_facts）
        field_name = _infer_field(rows, ev_seq, quote)
        item = {"seq": ev_seq, "quote": quote}
        if field_name and field_name != "unknown":
            item["field"] = field_name
        evidence.append(item)

    if category == "relationship" and certainty == "present":
        def _is_strong(entry: dict) -> bool:
            field = entry.get("field") or ""
            # 数据集用 attitudes/support/exec_*；对话抽取会产出 relationship.* 字段
            return (
                field in RELATIONSHIP_STRONG_FIELDS or field.startswith("relationship")
            ) and any(kw in (entry.get("quote") or "") for kw in RELATIONSHIP_CHANGE_KEYWORDS)

        strong = any(_is_strong(e) for e in evidence)
        if not strong:
            certainty = "uncertain"
            stats["relationship_evidence_guard"] += 1

    if category == "timeline" and certainty == "present":
        changed = any(kw in (e.get("quote") or "") for e in evidence for kw in TIMELINE_CHANGE_KEYWORDS)
        from_timeline = any(
            str(e.get("field") or "").startswith(TIMELINE_STRONG_PREFIXES) for e in evidence
        )
        if not (changed and from_timeline):
            certainty = "uncertain"
            stats["timeline_evidence_guard"] += 1

    if certainty == "present" and not evidence:
        # 没有可核对证据就不能算 present
        certainty = "uncertain"
        stats["present_without_evidence"] += 1

    return {"status": certainty, "level": level, "claim": basis, "evidence": evidence, "gaps": gaps}


def apply_latch(prev: Optional[dict], block: dict, state: str, audit: Counter) -> dict:
    """风险维持：一旦 present，只有「状态=消除 + 反证原文」才允许降级。

    对应业务原则：风险正常情况下维持；消除必须有充足依据。
    """
    if not prev or prev.get("status") != "present" or block.get("status") == "present":
        return block
    sufficient = (
        state == "消除"
        and bool(block.get("evidence"))
        and any(
            kw in (e.get("quote") or "")
            for e in block["evidence"]
            for kw in COUNTER_EVIDENCE_KEYWORDS
        )
    )
    if sufficient:
        return block
    audit["latch_kept"] += 1
    return {
        "status": "present",
        "level": prev.get("level", "medium"),
        "claim": prev.get("claim", ""),
        "evidence": [dict(e) for e in prev.get("evidence", [])],
        "gaps": list(prev.get("gaps", [])),
    }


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
    last_blocks: Dict[str, Optional[dict]] = {c: None for c in CATEGORIES}
    snapshots: List[Dict[str, Any]] = []
    calls = 0
    audit: Counter = Counter()
    audit_samples: List[str] = []

    try:
        workers = max(1, int(os.getenv("JUDGE_CONCURRENCY", "5")))
    except ValueError:
        workers = 5

    for index, row in enumerate(rows):
        seq = int(row["seq"])
        cands = set(candidates_by_seq.get(seq, set()))
        risks: Dict[str, Any] = {}
        candidate_cats = [cat for cat in CATEGORIES if cat in cands]
        texts: Dict[str, str] = {}

        for cat in CATEGORIES:
            if cat not in cands:
                risks[cat] = _blank_block("分类未命中：本帧无该类相关变化")

        def call_one(cat: str) -> tuple[str, str]:
            messages = ra.build_messages(rows, outputs[cat], index, CN[cat], prev_state[cat])
            resp = ra.call_model(messages, key, base, model, label=f"{case_id}/seq{seq}/{CN[cat]}")
            content, _usage = ra.extract_content(resp)
            return cat, ra.clean_content(content)

        if dry_run:
            for cat in candidate_cats:
                texts[cat] = f"类型：{CN[cat]}\n状态：无\n确定性：absent\n等级：low\n依据：无\n缺口：无"
        elif workers > 1 and len(candidate_cats) > 1:
            with ThreadPoolExecutor(max_workers=min(workers, len(candidate_cats))) as pool:
                futures = {pool.submit(call_one, cat): cat for cat in candidate_cats}
                for future in as_completed(futures):
                    cat, text = future.result()
                    texts[cat] = text
                    calls += 1
        else:
            for cat in candidate_cats:
                cat, text = call_one(cat)
                texts[cat] = text
                calls += 1

        for cat in candidate_cats:
            text = texts[cat]
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                ra.check_content(text, seq, CN[cat], prev_state[cat], rows, index)
            warned = buf.getvalue()
            if warned:
                warn_count = warned.count("[警告]")
                audit["check_warning"] += warn_count
                audit["check_warning_blocks"] += 1
                if len(audit_samples) < 5:
                    audit_samples.append(f"seq{seq}/{cat}: " + warned.strip().splitlines()[0][:80])
            fields = ra.parse_fields(text)
            state_value = fields.get("状态") or ""
            before_latch = audit["latch_kept"]
            block = _parse_block(text, rows, index, cat, audit)
            block = apply_latch(last_blocks.get(cat), block, state_value, audit)
            last_blocks[cat] = block
            risks[cat] = block

            if audit["latch_kept"] > before_latch:
                prev_state[cat] = "存续"
            elif state_value in ra.RISK_STATES:
                prev_state[cat] = state_value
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
    normalize_format(snapshots, rows)
    apply_budget_gate(snapshots, rows)
    carry_budget_evidence(snapshots, rows)
    sanitize_evidence(snapshots, rows)
    # 等级规则：默认开启。实测帧级等级准确率 0.167→0.669，
    # 配合竞争 onset 修复后 End-to-end 0.531→0.647。
    if os.getenv("JUDGE_LEVEL_RULE", "1").strip() != "0":
        apply_frame_levels(snapshots, len(rows))
        audit["level_rule"] = 1
    return {
        "case_id": case_id,
        "model": model or "dry-run",
        "calls": calls,
        "audit": dict(audit),
        "audit_samples": audit_samples,
        "snapshots": snapshots,
    }


def apply_budget_gate(snapshots: List[Dict[str, Any]], rows: List[Dict[str, Any]]) -> None:
    """预算风险只认“具体预算动作”，泛化表述不算。

    - 报价区间：需要同时有时间压力或预算收紧信号（案例 02/09 才成立）；
    - 其他情况：必须出现冻结/削减/批复/报价/未批等具体动作；
    - 只有“预算口径收紧/可能跨年审批”这类表述时降为 uncertain。
    """
    range_keywords = ("区间报价", "报价区间")
    pressure_keywords = ("冻结", "削减", "未批", "跨年", "收紧", "待批", "没批", "预算口径")
    action_keywords = ("冻结", "削减", "批复", "报价", "未批", "待批", "没批", "拒绝")
    row_by_seq = {int(row["seq"]): row for row in rows}
    # 预算压力是累积信号：一旦出现“跨年/收紧”等提示，后续报价区间才成立
    pressure_seqs: set[int] = set()
    seen_pressure = False
    for seq in sorted(row_by_seq):
        if any(word in json.dumps(row_by_seq[seq], ensure_ascii=False) for word in pressure_keywords):
            seen_pressure = True
        if seen_pressure:
            pressure_seqs.add(seq)
    # 每个案例只判一次：看预算首次成立的帧；不成立则整案降级（避免逐帧误杀）
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for snap in snapshots:
        grouped.setdefault(str(snap.get("case_id") or ""), []).append(snap)
    for case_snaps in grouped.values():
        present = [
            snap
            for snap in case_snaps
            if ((snap.get("risks") or {}).get("budget") or {}).get("status") == "present"
        ]
        if not present:
            continue
        # 找到第一个“具体预算动作”帧（报价区间或冻结/批复等）；之前的 present 一律视为过报
        concrete_seq: int | None = None
        qualified = False
        for snap in sorted(present, key=lambda item: int(item["seq"])):
            risks = snap.get("risks") or {}
            budget = risks.get("budget") or {}
            quotes = " ".join(
                str(item.get("quote") or "") for item in (budget.get("evidence") or [])
            )
            row = row_by_seq.get(int(snap["seq"])) or {}
            row_text = json.dumps(row, ensure_ascii=False)
            has_range = any(word in quotes for word in range_keywords) or "quote_range" in row_text
            has_action = any(word in quotes for word in action_keywords)
            if not (has_range or has_action):
                continue
            concrete_seq = int(snap["seq"])
            if has_range:
                qualified = (risks.get("timeline") or {}).get("status") == "present" or concrete_seq in pressure_seqs
            else:
                qualified = has_action
            break
        if not qualified or concrete_seq is None:
            for snap in present:
                snap["risks"]["budget"]["status"] = "uncertain"
                snap["risks"]["budget"]["level"] = "low"
            continue
        # 具体动作之前若模型已提前报 present，降级；之后保留
        for snap in present:
            if int(snap["seq"]) < concrete_seq:
                snap["risks"]["budget"]["status"] = "uncertain"
                snap["risks"]["budget"]["level"] = "low"

def carry_budget_evidence(
    snapshots: List[Dict[str, Any]], rows: List[Dict[str, Any]]
) -> None:
    """预算证据是既成事实：后续帧即使判 uncertain，也保留最近一次预算证据。

    模型漏引时，从当前帧的 new_facts / changes 里补一条原文（只引用、不编造），
    让 Agent B 在预算尚未正式成立时仍能看到“跨年/收紧”等延期信号。
    """
    row_by_seq = {int(row["seq"]): row for row in rows}
    pressure_keywords = ("跨年", "收紧", "预算口径", "冻结", "削减")
    previous: Dict[str, Any] | None = None
    for snap in snapshots:
        seq = int(snap["seq"])
        budget = (snap.get("risks") or {}).get("budget") or {}
        evidence = budget.get("evidence") or []
        if not evidence and budget.get("status") == "uncertain":
            row = row_by_seq.get(seq) or {}
            candidates: List[tuple[str, str]] = []
            for fact in row.get("new_facts") or []:
                if isinstance(fact, str):
                    candidates.append(("new_facts", fact))
            for change in row.get("changes") or []:
                field = str(change.get("field") or "")
                quote = str(change.get("evidence") or change.get("new") or "")
                if field.startswith("budget") or "预算" in quote:
                    candidates.append((field or "budget", quote))
            for field, quote in candidates:
                if quote and any(word in quote for word in pressure_keywords):
                    budget["evidence"] = [{"seq": seq, "field": field, "quote": quote}]
                    break
            evidence = budget.get("evidence") or []
        if evidence:
            previous = {
                "evidence": [dict(item) for item in evidence],
                "claim": budget.get("claim") or "",
            }
            continue
        if previous is not None and budget.get("status") != "absent":
            budget["evidence"] = [dict(item) for item in previous["evidence"]]
            if not budget.get("claim") or budget.get("claim") == "无":
                budget["claim"] = previous["claim"]


def sanitize_evidence(snapshots: List[Dict[str, Any]], rows: List[Dict[str, Any]]) -> None:
    """把模型引用的证据对齐到原文：找不到完整引用时，用最长可定位前缀替换。"""
    corpus: Dict[int, str] = {}
    buffer = ""
    for row in sorted(rows, key=lambda item: int(item["seq"])):
        buffer += " " + json.dumps(row, ensure_ascii=False)
        corpus[int(row["seq"])] = buffer
    for snap in snapshots:
        text = corpus.get(int(snap["seq"]), "")
        if not text:
            continue
        for block in (snap.get("risks") or {}).values():
            evidence = (block or {}).get("evidence") or []
            for item in evidence:
                quote = str(item.get("quote") or "")
                if not quote or quote in text:
                    continue
                matched = 0
                for length in range(len(quote), 5, -1):
                    if quote[:length] in text:
                        matched = length
                        break
                if matched:
                    start = text.find(quote[:matched])
                    item["quote"] = text[start : start + min(len(quote), 200)]


def candidate_mode() -> str:
    """候选策略：hybrid（默认）| full | router。"""
    return (os.getenv("JUDGE_CANDIDATE_MODE", "hybrid") or "hybrid").strip().lower()


def candidates_from_router(case_dir: str | Path) -> Dict[int, Set[str]]:
    """用分类层（L1+L3+L4）生成每帧的候选类别。"""
    from src.memory.loader import load_case

    frames, _ = load_case(case_dir)
    out: Dict[int, Set[str]] = {}
    for frame in frames:
        cats: Set[str] = set()
        for ch in frame.changes:
            res = risk_router.route_change(frame.seq, ch.idx, ch.field, ch.quote, ch.new_text)
            cats.update(c.risk_type for c in res.candidates)
        out[frame.seq] = cats
    return out


def candidates_for_case(case_dir: str | Path) -> Dict[int, Set[str]]:
    """按候选策略返回实际判定的类别。

    hybrid：decision_chain + budget 始终判，其余三类按路由候选。
    full：五类全判。router：严格路由候选。
    """
    router = candidates_from_router(case_dir)
    mode = candidate_mode()
    if mode == "router":
        return router
    if mode == "full":
        return {seq: set(CATEGORIES) for seq in router}
    return {seq: set(cats) | set(HYBRID_CORE) for seq, cats in router.items()}

