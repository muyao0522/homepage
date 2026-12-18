# -*- coding: utf-8 -*-
"""打分器字段审计 + 实测验证。

A. 列出打分器实际读取的字段，标注它属于「风险输出」还是「上下文」
B. 全量 354 帧上跑：金标风险 / 预测风险 × 完整上下文 / 去掉阶段
C. 风险输出字段的实际分布（status/level/evidence/gaps），看哪些分支真的会被触发

  agentB\\agentb\\.venv\\Scripts\\python.exe agentA\\tools\\outcome_field_audit.py
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agentA" / "kernel"))
sys.path.insert(0, str(ROOT / "agentB" / "agentb" / "src"))

import risk_judge  # noqa: E402
from agent_b.outcome import predict_outcome  # noqa: E402

DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]


def gold_risk_snapshot(case_dir: Path) -> dict:
    feats = [json.loads(l) for l in (case_dir / "features.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    labels = [json.loads(l) for l in (case_dir / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    out = {}
    for f, lab in zip(feats, labels):
        risks = {}
        for cat, item in lab["risks"].items():
            risks[cat] = {"status": item["status"], "level": item["level"],
                          "claim": "（金标）", "evidence": item.get("evidence") or [],
                          "gaps": item.get("gaps") or []}
        out[int(f["seq"])] = {
            "case_id": f["case_id"], "seq": f["seq"],
            "context": {"stage": f.get("stage_after"), "cadence": f.get("cadence", {})},
            "risks": risks,
        }
    return out


def pred_risk_snapshots(case_dir: Path) -> dict:
    snaps = risk_judge.judge_file(case_dir)
    shared_default = "medium"
    for s in snaps:
        risks = s["risks"]
        shared = next((v["level"] for v in risks.values() if v["status"] == "present"), shared_default)
        for cat in ("budget", "decision_chain"):
            if risks[cat]["status"] == "absent":
                risks[cat]["status"] = "uncertain"
                risks[cat]["level"] = shared
    return {int(s["seq"]): s for s in snaps}


def gold_outcome(case_dir: Path) -> str:
    line = (case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0]
    return json.loads(line)["final_outcome"]


def run(snapshots: dict, gold: str, neutral_stage: bool) -> Counter:
    hit = Counter()
    os.environ["OUTCOME_MODE"] = "rule"
    for seq, snap in snapshots.items():
        s = json.loads(json.dumps(snap))  # deep copy
        if neutral_stage:
            s["context"] = {"stage": "未知", "cadence": {}}
        r = predict_outcome(s)
        hit["total"] += 1
        hit["correct"] += int(r["pred_outcome"] == gold)
        hit[f"pred:{r['pred_outcome']}"] += 1
    return hit


def main() -> None:
    print("=" * 78)
    print("A. 打分器读取的字段")
    print("=" * 78)
    print("  风险输出字段      risks[cat].status / level / evidence[].quote / gaps")
    print("  快照上下文        context.stage（阶段）/ context.cadence.days_since_first（天数）")
    print("  代码内关键词      evidence[].quote 里匹配：跨年/冻结、调岗/观望、POC/比价 等")
    print("  注：status/level/evidence/gaps 属于风险输出；stage/cadence 属于快照 context")

    print("\n" + "=" * 78)
    print("B. 全量 354 帧实测（rule 模式）")
    print("=" * 78)
    rows = []
    for case_dir in sorted(DATA.glob("case_*")):
        g = gold_outcome(case_dir)
        gold_snaps = gold_risk_snapshot(case_dir)
        pred_snaps = pred_risk_snapshots(case_dir)
        for name, snaps in (("金标风险", gold_snaps), ("预测风险", pred_snaps)):
            full = run(snaps, g, neutral_stage=False)
            neutral = run(snaps, g, neutral_stage=True)
            rows.append((case_dir.name, g, name,
                         full["correct"], full["total"],
                         neutral["correct"], neutral["total"]))

    print(f"{'案例':8s}{'金标':5s}{'风险输入':9s}{'完整上下文':>12s}{'去掉阶段':>10s}")
    for case, g, name, c1, t1, c2, t2 in rows:
        print(f"{case:8s}{g:5s}{name:9s}{c1:>5d}/{t1:<6d}{c2:>5d}/{t2:<5d}")

    for name in ("金标风险", "预测风险"):
        c1 = sum(r[3] for r in rows if r[2] == name)
        t1 = sum(r[4] for r in rows if r[2] == name)
        c2 = sum(r[5] for r in rows if r[2] == name)
        t2 = sum(r[6] for r in rows if r[2] == name)
        print(f"\n{name}：完整上下文 {c1}/{t1} = {c1/t1:.3f}；去掉阶段 {c2}/{t2} = {c2/t2:.3f}")

    print("\n" + "=" * 78)
    print("C. 风险输出字段的实际分布（预测风险，354 帧）")
    print("=" * 78)
    status = Counter()
    level = Counter()
    ev_cnt = Counter()
    gap_cnt = Counter()
    allow_kw = Counter()
    for case_dir in sorted(DATA.glob("case_*")):
        for snap in pred_risk_snapshots(case_dir).values():
            for cat in CATS:
                item = snap["risks"][cat]
                status[(cat, item["status"])] += 1
                level[(cat, item["level"])] += 1
                ev_cnt[len(item.get("evidence") or [])] += 1
                gap_cnt[len(item.get("gaps") or [])] += 1
                for ev in item.get("evidence") or []:
                    q = ev.get("quote", "")
                    if any(w in q for w in ("跨年", "冻结", "调价", "POC", "比价", "选型", "调岗", "观望", "取消", "忙")):
                        allow_kw[cat] += 1
    print("status 分布：")
    for cat in CATS:
        print(f"  {cat:16s} " + "  ".join(f"{s}={status[(cat, s)]}" for s in ("present", "uncertain", "absent")))
    print("\nlevel 分布：")
    for cat in CATS:
        vals = {lv: level[(cat, lv)] for lv in ("low", "medium", "high", "critical") if level[(cat, lv)]}
        print(f"  {cat:16s} {vals}")
    print(f"\n证据条数分布：{dict(sorted(ev_cnt.items()))}")
    print(f"缺口条数分布：{dict(sorted(gap_cnt.items()))}")
    print(f"关键词加分命中：{dict(allow_kw)}")


if __name__ == "__main__":
    main()
