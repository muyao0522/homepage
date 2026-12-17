#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""风险判定板块（v1，冻结版）——供模块 3/4 调用的稳定接口。

【它做什么】
输入一个商机的 features.jsonl（逐帧变化流），输出逐帧的 RiskSnapshot（官方 schema）：
五类风险的 status / level / claim / evidence / gaps。

【对外接口（模块 3/4 只需要这几个）】
    from risk_judge import judge_snapshots, judge_file, CATEGORIES, SPEC_VERSION
    snaps  = judge_snapshots(features_rows)      # 离线，默认走冻结结果
    snaps  = judge_file("path/to/features.jsonl")
    errors = validate_snapshots(snaps, features_rows)   # V1–V10 可校验部分

【两种运行模式】
- 离线（默认）：读 rules_eval/onsets_frozen.json，不联网、结果确定。
  冻结表只覆盖已判定过的 case；新 case 会自动退回在线模式。
- 在线（--live）：调用 DeepSeek 做语义判定（onset），默认 3 轮多数决，响应带缓存。

【判定原理（口径已按数据锁定，见 rules_eval/口径表.md）】
1. 让 LLM 判断五类风险各自的 onset（风险从第几帧起成立），一次给全 case；
2. 3 轮投票取多数，得到稳定的 onset；
3. 由程序把 onset 展成逐帧状态（锁存：成立后不再消失，符合金标的阶跃形态）；
4. 等级按快照级口径（present→medium / absent→low），缺口用文档模板；
5. 证据由程序从 changes[].evidence 逐字回填，保证 V4 可回溯。

【版本与冻结】
SPEC_VERSION 与 rules_eval/FROZEN_v1.json 一一对应；改 prompt / 改口径必须升版本并重跑评测。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

AGENT_A = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if str(AGENT_A) not in sys.path:
    sys.path.insert(0, str(AGENT_A))

import risk_llm_judge as _llm  # 复用同一份 prompt 与调用逻辑（单一事实源）
from sale_paths import PKG as DATASET  # noqa: E402

SPEC_VERSION = "risk_judge_v1"
LOCK_PATH = HERE / "rules_eval" / "FROZEN_v1.json"
CATEGORIES = _llm.CATEGORIES
CN = _llm.CAT_CN

FROZEN_PATH = HERE / "rules_eval" / "onsets_frozen.json"

# 缺口模板：docs/02 §2.8
GAPS = {
    "budget": ["预算额度", "审批层级", "上会/批复时间"],
    "decision_chain": ["最终决策人", "评审节点", "采购/法务参与情况"],
    "competition": ["竞品名称与进展", "客户选型标准"],
    "timeline": ["目标节点", "关键前置条件"],
    "relationship": ["关键人当前状态", "后续推动人"],
}
# 等级口径：docs/02 §2.5（快照级；absent 恒为 low）
LEVEL_PRESENT = "medium"
LEVEL_ABSENT = "low"


# ---------------------------------------------------------------- 冻结表

def spec_fingerprint() -> str:
    """口径指纹：prompt + 缺口模板 + 等级口径。任何一处改动都会变，用于检测漂移。"""
    blob = json.dumps({
        "system": _llm.SYSTEM,
        "gaps": GAPS,
        "level": [LEVEL_PRESENT, LEVEL_ABSENT],
        "categories": CATEGORIES,
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def check_lock() -> Optional[str]:
    """与冻结核对文件比对，返回告警文本（None = 一致）。"""
    if not LOCK_PATH.is_file():
        return None
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    want = lock.get("spec_fingerprint")
    now = spec_fingerprint()
    if want and want != now:
        return (f"口径指纹不一致（冻结 {want[:12]}… / 当前 {now[:12]}…）："
                f"prompt 或模板被改过，冻结表可能已失效，请重跑 --freeze 并更新 FROZEN_v1.json")
    return None


def load_frozen() -> Dict[str, Dict[str, Any]]:
    if not FROZEN_PATH.is_file():
        return {}
    return json.loads(FROZEN_PATH.read_text(encoding="utf-8")).get("cases", {})


def save_frozen(cases: Dict[str, Dict[str, Any]], meta: Optional[dict] = None) -> None:
    FROZEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    FROZEN_PATH.write_text(json.dumps({
        "spec_version": SPEC_VERSION,
        "generated_by": "risk_judge.py --freeze",
        "note": "每类存 onset_seq 与证据字段；quote 由程序从 changes[].evidence 回填",
        "meta": meta or {},
        "cases": cases,
    }, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- 在线判定

def judge_online(case_id: str, rows: List[dict], cfg, samples: int = 3) -> Dict[str, Dict[str, Any]]:
    """调用 LLM 判定 onset，多轮投票。返回 {类别: {onset_seq, field, votes}}。"""
    payloads = []
    for s in range(samples):
        payloads.append(_llm.judge_case(case_id, rows, cfg, dry_run=False, sample=s))
    onsets, agree = _llm.aggregate(payloads)
    out: Dict[str, Dict[str, Any]] = {}
    for cat in CATEGORIES:
        seq = onsets.get(cat)
        field = None
        if seq is not None:
            for payload in payloads:                      # 取多数结果对应的那条样本
                item = (payload.get("onsets") or {}).get(cat) or {}
                if item.get("onset_seq") == seq:
                    field = (item.get("evidence") or {}).get("field")
                    break
        out[cat] = {"onset_seq": seq, "field": field, "votes": agree.get(cat)}
    return out


# ---------------------------------------------------------------- 物化

def _evidence(rows: List[dict], seq: int, field: Optional[str]) -> Optional[dict]:
    for row in rows:
        if int(row["seq"]) != seq:
            continue
        cands = [ch for ch in row.get("changes", []) if ch.get("evidence")]
        if field:
            for ch in cands:
                if ch.get("field") == field:
                    return {"seq": seq, "field": field, "quote": ch["evidence"]}
        if cands:
            return {"seq": seq, "field": cands[0].get("field"), "quote": cands[0]["evidence"]}
    return None


def snapshots_for(case_id: str, rows: List[dict], onsets: Dict[str, Dict[str, Any]]) -> List[dict]:
    """把 onset 展成逐帧 RiskSnapshot（锁存语义）。"""
    out = []
    for row in rows:
        seq = int(row["seq"])
        risks: Dict[str, dict] = {}
        for cat in CATEGORIES:
            item = onsets.get(cat) or {}
            on = item.get("onset_seq")
            present = on is not None and seq >= on
            ev = _evidence(rows, on, item.get("field")) if present else None
            risks[cat] = {
                "status": "present" if present else "absent",
                "level": LEVEL_PRESENT if present else LEVEL_ABSENT,
                "claim": (f"seq{on} 起该项风险成立：{(ev or {}).get('quote','')[:40]}" if present
                          else "未检出，按当前口径判为 absent"),
                "evidence": [ev] if ev else [],
                "gaps": list(GAPS[cat]) if present else [],
            }
        out.append({
            "case_id": case_id,
            "seq": seq,
            "context": {"stage": row.get("stage_after"), "cadence": row.get("cadence", {})},
            "risks": risks,
        })
    return out


# ---------------------------------------------------------------- 接口

def judge_snapshots(rows: List[dict], case_id: Optional[str] = None,
                    live: bool = False, cfg=None, samples: int = 3,
                    frozen: Optional[Dict[str, dict]] = None) -> List[dict]:
    """主接口：features 行 -> RiskSnapshot 列表。"""
    case_id = case_id or str(rows[0].get("case_id") or "unknown")
    frozen = frozen if frozen is not None else load_frozen()
    if not live and case_id in frozen:
        warn = check_lock()
        if warn:
            print(f"[risk_judge] 警告：{warn}", file=sys.stderr)
        onsets = frozen[case_id]
    else:
        onsets = judge_online(case_id, rows, cfg, samples=samples)
    return snapshots_for(case_id, rows, onsets)


def judge_file(path: str | Path, **kw) -> List[dict]:
    p = Path(path)
    if p.is_dir():
        p = p / "features.jsonl"
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    return judge_snapshots(rows, **kw)


def validate_snapshots(snaps: List[dict], rows: List[dict]) -> List[str]:
    """V1–V10 中可自动校验的部分（schema 由官方 risk.schema.json 另行校验）。"""
    errs: List[str] = []
    if len(snaps) != len(rows):
        errs.append(f"V10 行数不符：{len(snaps)} vs {len(rows)}")
    keys = [(s["case_id"], s["seq"]) for s in snaps]
    if len(set(keys)) != len(keys):
        errs.append("V10 存在重复 (case_id, seq)")
    expect = {(str(r["case_id"]), int(r["seq"])) for r in rows}
    if set(keys) != expect:
        errs.append("V2 键集合与输入不一致")
    ev_index = {int(r["seq"]): [ch.get("evidence") for ch in r.get("changes", []) if ch.get("evidence")]
                for r in rows}
    for s in snaps:
        seq = int(s["seq"])
        risks = s.get("risks") or {}
        if set(risks) != set(CATEGORIES):
            errs.append(f"V3 seq{seq} 五类不齐")
            continue
        levels = set()
        for cat, item in risks.items():
            st, lv = item.get("status"), item.get("level")
            if st not in ("present", "uncertain", "absent"):
                errs.append(f"V6 seq{seq}/{cat} status 非法：{st}")
            if lv not in ("low", "medium", "high", "critical"):
                errs.append(f"V7 seq{seq}/{cat} level 非法：{lv}")
            evs = item.get("evidence") or []
            if st == "present" and not evs:
                errs.append(f"V6 seq{seq}/{cat} present 但无证据")
            if st in ("absent", "uncertain") and evs:
                errs.append(f"V6 seq{seq}/{cat} {st} 却有证据")
            if not (item.get("claim") or "").strip():
                errs.append(f"V8 seq{seq}/{cat} claim 为空")
            for ev in evs:
                if int(ev.get("seq", 10 ** 9)) > seq:
                    errs.append(f"V5 seq{seq}/{cat} 证据时序越界")
                if ev.get("quote") not in ev_index.get(int(ev.get("seq", -1)), []):
                    errs.append(f"V4 seq{seq}/{cat} quote 无法回溯")
            if st == "absent" and lv != "low":
                errs.append(f"V7 seq{seq}/{cat} absent 但 level≠low")
            if st != "absent":
                levels.add(lv)
        if len(levels) > 1:
            errs.append(f"V7 seq{seq} 同一快照内等级不一致")
    return errs


# ---------------------------------------------------------------- CLI

def _load_rows(p: Path) -> List[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8-sig").splitlines() if l.strip()]


def _eval(snaps: List[dict], rows: List[dict], labels_path: Path) -> str:
    gold = {int(json.loads(l)["seq"]): json.loads(l)["risks"]
            for l in labels_path.read_text(encoding="utf-8-sig").splitlines() if l.strip()}
    stat = {c: [0, 0, 0] for c in CATEGORIES}
    for s in snaps:
        seq = int(s["seq"])
        for cat in CATEGORIES:
            gp = gold[seq][cat]["status"] == "present"
            pp = s["risks"][cat]["status"] == "present"
            t = stat[cat]
            if gp and pp: t[0] += 1
            elif pp: t[1] += 1
            elif gp: t[2] += 1
    lines = []
    fs = []
    for cat in CATEGORIES:
        tp, fp, fn = stat[cat]
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        fs.append(f)
        lines.append(f"  {cat:15s} P={p:.3f} R={r:.3f} F1={f:.3f}  tp={tp} fp={fp} fn={fn}")
    lines.append(f"  macro F1 = {sum(fs)/len(fs):.3f}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="风险判定板块 v1（冻结版）")
    ap.add_argument("--input", help="case 目录或 features.jsonl")
    ap.add_argument("--out", help="预测输出 jsonl")
    ap.add_argument("--live", action="store_true", help="走在线 LLM 判定（默认用冻结表）")
    ap.add_argument("--samples", type=int, default=3)
    ap.add_argument("--env-file")
    ap.add_argument("--model")
    ap.add_argument("--freeze", action="store_true", help="把 --input 指向的 case 判定结果写入冻结表")
    ap.add_argument("--eval", action="store_true", help="与同目录 risk_labels.jsonl 比对")
    ap.add_argument("--validate", action="store_true", help="跑 V1–V10 可校验部分")
    args = ap.parse_args()

    if args.env_file:
        _llm.load_env_file(Path(args.env_file))
    cfg = _llm.resolve_config(args)

    if args.freeze:
        frozen = load_frozen()
        targets = sorted(p for p in (DATASET / "01_训练集").iterdir() if p.is_dir()) + \
                  sorted(p for p in (DATASET / "02_学生测试集").iterdir() if p.is_dir())
        for case_dir in targets:
            rows = _load_rows(case_dir / "features.jsonl")
            case_id = str(rows[0]["case_id"])
            print(f"[{case_id}] 在线判定 {args.samples} 轮…")
            frozen[case_id] = judge_online(case_id, rows, cfg, samples=args.samples)
            print("  → " + ", ".join(f"{c}={frozen[case_id][c]['onset_seq']}" for c in CATEGORIES))
        save_frozen(frozen, {"model": cfg[2], "samples": args.samples})
        print(f"已冻结 {len(frozen)} 个 case -> {FROZEN_PATH}")
        return 0

    if not args.input:
        print("用法：--input <case 目录|features.jsonl> [--out x.jsonl] [--live] [--eval] [--validate]")
        return 2

    snaps = judge_file(args.input, live=args.live, cfg=cfg, samples=args.samples)
    rows = _load_rows(Path(args.input) / "features.jsonl" if Path(args.input).is_dir() else Path(args.input))

    if args.out:
        Path(args.out).write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in snaps) + "\n",
                                  encoding="utf-8")
        print(f"已写出 {len(snaps)} 行 -> {args.out}")
    if args.validate:
        errs = validate_snapshots(snaps, rows)
        print(f"校验：{'通过' if not errs else f'{len(errs)} 项问题'}")
        for e in errs[:10]:
            print("  -", e)
    if args.eval:
        labels = (Path(args.input) / "risk_labels.jsonl" if Path(args.input).is_dir()
                  else Path(args.input).with_name("risk_labels.jsonl"))
        print(_eval(snaps, rows, labels))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
