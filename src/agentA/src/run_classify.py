# -*- coding: utf-8 -*-
"""分类层跑批：在数据集上执行 L1/L3/L4，输出覆盖率与「起点证据召回」。

    cd agentA
    python -m src.run_classify --split "..\\测试数据\\北科大_商机风险诊断_学生包_V3_6+2\\01_训练集"
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.risk_core import risk_router  # noqa: E402
CN, RISK_TYPES, route_change = risk_router.CN, risk_router.RISK_TYPES, risk_router.route_change
from src.memory.loader import Frame, load_case  # noqa: E402


def load_gold(case_dir: Path) -> Dict[int, Dict[str, Any]]:
    p = case_dir / "risk_labels.jsonl"
    if not p.exists():
        return {}
    return {int(r["seq"]): r["risks"] for r in (json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip())}


def route_frames(frames: List[Frame], semantic_fn=None):
    """返回 ({(case,seq): [RouteResult]}, 统计)"""
    by_frame = {}
    kinds = Counter()
    for frame in frames:
        rows = []
        for ch in frame.changes:
            res = route_change(frame.seq, ch.idx, ch.field, ch.quote, ch.new_text,
                               semantic_fn(ch.quote) if semantic_fn else None)
            rows.append(res)
            if res.excluded:
                kinds["background"] += 1
            elif res.primary is None:
                kinds["unrouted"] += 1
            elif any(c.source == "field_strong" for c in res.candidates):
                kinds["strong"] += 1
            else:
                kinds["weak_or_keyword"] += 1
        by_frame[(frame.case_id, frame.seq)] = rows
    return by_frame, kinds


def onset_recall(case_dir: Path, by_frame) -> Dict[str, Any]:
    """金标每类风险的「起点证据」是否被路由到该类。

    只在 onset 帧测一次（风险成立后会在后续帧重复出现，重复测没有意义）。
    """
    gold = load_gold(case_dir)
    frames = load_case(case_dir)[0]
    frame_by_seq = {f.seq: f for f in frames}
    hit = Counter()
    total = Counter()
    missed = []

    # 每类只取首次 present 的那一帧
    onset = {}
    for seq in sorted(gold):
        for cat in RISK_TYPES:
            item = gold[seq].get(cat) or {}
            if item.get("status") == "present" and cat not in onset:
                onset[cat] = seq

    for cat, seq in onset.items():
        total[cat] += 1
        frame = frame_by_seq.get(seq)
        if frame is None:
            continue
        ev = ((gold[seq][cat].get("evidence") or [{}])[0]) or {}
        ev_seq = int(ev.get("seq") or seq)
        ev_field = ev.get("field")
        ev_quote = (ev.get("quote") or "").strip()

        src_frame = frame_by_seq.get(ev_seq, frame)
        rows = {r.change_idx: r for r in by_frame.get((frame.case_id, ev_seq), [])}

        # 先按字段找，再按原句找
        target = None
        for ch in src_frame.changes:
            if ev_field and ch.field == ev_field:
                target = ch
                break
        if target is None and ev_quote:
            for ch in src_frame.changes:
                if ch.quote.strip() == ev_quote:
                    target = ch
                    break
        res = rows.get(target.idx) if target else None

        if res and cat in [c.risk_type for c in res.candidates]:
            hit[cat] += 1
        else:
            missed.append({
                "case": frame.case_id, "onset": seq, "risk": cat,
                "evidence_seq": ev_seq, "field": ev_field,
                "routed": res.primary if res else None,
                "excluded": (res.excluded.get("reason") if res and res.excluded else None),
            })

    return {
        "per_category": {c: {"hit": hit[c], "total": total[c]} for c in RISK_TYPES},
        "overall": {"hit": sum(hit.values()), "total": sum(total.values())},
        "missed": missed,
    }


def evidence_recall(case_dir: Path, by_frame) -> Dict[str, Any]:
    """金标全部证据（不只起点）：每条证据所在变化项，是否被路由到对应类别。"""
    gold = load_gold(case_dir)
    frames = {f.seq: f for f in load_case(case_dir)[0]}
    hit = total = excluded = 0
    miss = []
    for seq, risks in gold.items():
        for cat in RISK_TYPES:
            item = risks.get(cat) or {}
            if item.get("status") != "present":
                continue
            for ev in item.get("evidence") or []:
                ev_seq = int(ev.get("seq") or seq)
                fr = frames.get(ev_seq)
                if fr is None:
                    continue
                ch = None
                if ev.get("field"):
                    ch = next((c for c in fr.changes if c.field == ev["field"]), None)
                if ch is None and ev.get("quote"):
                    ch = next((c for c in fr.changes if c.quote.strip() == ev["quote"].strip()), None)
                if ch is None:
                    continue
                total += 1
                res = next((r for r in by_frame.get((fr.case_id, ev_seq), []) if r.change_idx == ch.idx), None)
                if res and cat in [c.risk_type for c in res.candidates]:
                    hit += 1
                else:
                    if res and res.excluded:
                        excluded += 1
                    miss.append({"case": fr.case_id, "risk": cat, "field": ch.field,
                                 "routed": res.primary if res else None})
    return {"hit": hit, "total": total, "excluded": excluded, "missed": miss}


def onset_detail(case_dir: Path, by_frame) -> List[Dict[str, Any]]:
    """单案起点明细：每类风险的 onset、证据、路由结果。"""
    gold = load_gold(case_dir)
    frames = {f.seq: f for f in load_case(case_dir)[0]}
    onset = {}
    for seq in sorted(gold):
        for cat in RISK_TYPES:
            item = gold[seq].get(cat) or {}
            if item.get("status") == "present" and cat not in onset:
                onset[cat] = seq

    rows = []
    for cat, seq in onset.items():
        ev = ((gold[seq][cat].get("evidence") or [{}])[0]) or {}
        ev_seq = int(ev.get("seq") or seq)
        fld = ev.get("field")
        quote = (ev.get("quote") or "").strip()
        fr = frames.get(ev_seq)
        if fr is None:
            continue
        ch = next((c for c in fr.changes if fld and c.field == fld), None) \
            or next((c for c in fr.changes if c.quote.strip() == quote), None)
        res = next((x for x in by_frame.get((case_dir.name, ev_seq), []) if ch and x.change_idx == ch.idx), None)
        rows.append({
            "risk": CN[cat],
            "onset": seq,
            "evidence_seq": ev_seq,
            "field": ch.field if ch else fld,
            "quote": (ch.quote if ch else quote)[:40],
            "primary": CN.get(res.primary, res.primary) if res and res.primary else "—",
            "candidates": [CN[c.risk_type] for c in (res.candidates if res else [])],
            "excluded": (res.excluded.get("reason") if res and res.excluded else ""),
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default=None, help="数据集目录（含 case_*）")
    ap.add_argument("--case", default=None, help="只测单个案例目录")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    if args.case:
        case_dirs = [Path(args.case)]
    else:
        case_dirs = sorted(Path(args.split).glob("case_*"))
    all_frames = []
    by_frame_all = {}
    kinds_all = Counter()
    for case_dir in case_dirs:
        frames, _ = load_case(case_dir)
        by_frame, kinds = route_frames(frames)
        by_frame_all.update(by_frame)
        kinds_all.update(kinds)
        all_frames.extend(frames)

    total = sum(kinds_all.values())
    print(f"变化项 {total}")
    for k in ("background", "strong", "weak_or_keyword", "unrouted"):
        print(f"  {k:16s} {kinds_all[k]:4d}  ({kinds_all[k] / total:.0%})")

    cands = [len(r.candidates) for rows in by_frame_all.values() for r in rows if r.candidates]
    print(f"  平均候选数: {sum(cands) / len(cands):.2f}（{len(cands)} 条有候选）")

    print("\n=== 金标起点证据的类召回（每类只在 onset 帧测一次） ===")
    tot_hit = tot_all = 0
    all_missed = []
    for case_dir in case_dirs:
        rec = onset_recall(case_dir, by_frame_all)
        parts = []
        for cat, v in rec["per_category"].items():
            if v["total"]:
                parts.append(f"{CN[cat]} {v['hit']}/{v['total']}")
        print(f"  {case_dir.name}: " + "，".join(parts) if parts else f"  {case_dir.name}: 无金标")
        tot_hit += rec["overall"]["hit"]
        tot_all += rec["overall"]["total"]
        all_missed.extend(rec["missed"])
    if tot_all:
        print(f"\n总召回: {tot_hit}/{tot_all} = {tot_hit / tot_all:.3f}")

    ev_hit = ev_total = ev_excluded = 0
    ev_missed = []
    for case_dir in case_dirs:
        rec = evidence_recall(case_dir, by_frame_all)
        ev_hit += rec["hit"]
        ev_total += rec["total"]
        ev_excluded += rec["excluded"]
        ev_missed.extend(rec["missed"])
    if ev_total:
        print(f"\n金标全部证据（{ev_total} 条）路由命中: {ev_hit} = {ev_hit / ev_total:.3f}")
        print(f"  其中被排除为背景: {ev_excluded}")
        for m in ev_missed[:8]:
            print(f"  漏: {m['case']} {CN[m['risk']]} 字段={m['field']} 路由到={m['routed']}")
    if all_missed:
        print("\n漏路由明细（前 12 条）：")
        for m in all_missed[:12]:
            print(f"  {m['case']} onset={m['onset']} {CN[m['risk']]} 证据帧={m['evidence_seq']} "
                  f"字段={m['field']} 路由到={m['routed']} 排除={m['excluded']}")

    if args.case:
        print("\n=== 起点路由明细 ===")
        for row in onset_detail(Path(args.case), by_frame_all):
            print(f"  {row['risk']:5s} onset={row['onset']:<3d} 证据帧={row['evidence_seq']:<3d} "
                  f"{row['field'] or '—':28s} 主类={row['primary']:5s} 候选={row['candidates']} "
                  f"{'排除:' + row['excluded'] if row['excluded'] else ''}")
            print(f"        原话：{row['quote']}")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as fh:
            for (case_id, seq), rows in sorted(by_frame_all.items()):
                for r in rows:
                    fh.write(json.dumps({"case_id": case_id, **r.to_dict()}, ensure_ascii=False) + "\n")
        print(f"\n明细 -> {out}")


if __name__ == "__main__":
    main()


