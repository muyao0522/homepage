# -*- coding: utf-8 -*-
"""从金标构造 Agent B 的结局测试集（假设 Agent A 输出合格）。

每个案例取 3 个检查点：1/4 处、1/2 处、末帧；共 18 条。
输入严格按「五类风险输出格式」构造：status/level/claim/onset_seq/evidence/gaps。
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "测试数据" / "北科大_商机风险诊断_学生包_V3_6+2" / "01_训练集"
OUT = ROOT / "runs" / "outcome_testsets"
CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
CN = {"budget": "预算", "decision_chain": "决策链", "competition": "竞争",
      "timeline": "时间进度", "relationship": "客户关系"}


def load(case_dir: Path):
    feats = [json.loads(l) for l in (case_dir / "features.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    labels = [json.loads(l) for l in (case_dir / "risk_labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    gold = json.loads((case_dir / "outcome_labels.jsonl").read_text(encoding="utf-8").splitlines()[0])["final_outcome"]
    return feats, labels, gold


def build(case_dir: Path) -> list[dict]:
    feats, labels, gold = load(case_dir)
    n = len(feats)
    picks = sorted({max(1, n // 4), max(1, n // 2), n})
    # 每类风险的 onset（首次 present）
    onset = {}
    for cat in CATS:
        seqs = [int(lab["seq"]) for lab in labels if lab["risks"][cat]["status"] == "present"]
        onset[cat] = min(seqs) if seqs else None

    out = []
    for seq in picks:
        frame = feats[seq - 1]
        lab = labels[seq - 1]
        risks = {}
        for cat in CATS:
            item = lab["risks"][cat]
            ev = item.get("evidence") or []
            claim = (ev[0]["quote"][:40] if ev else f"{CN[cat]}无明确不利事实")
            risks[cat] = {
                "status": item["status"],
                "level": item["level"],
                "claim": claim,
                "onset_seq": onset[cat],
                "evidence": ev,
                "gaps": item.get("gaps") or [],
            }
        out.append({
            "test_id": f"{case_dir.name}_seq{seq}",
            "case_id": case_dir.name,
            "seq": seq,
            "gold_outcome": gold,
            "snapshot": {
                "case_id": case_dir.name,
                "seq": seq,
                "context": {"stage": frame.get("stage_after"), "cadence": frame.get("cadence", {})},
                "risks": risks,
            },
        })
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for case_dir in sorted(DATA.glob("case_*")):
        rows.extend(build(case_dir))
    with (OUT / "testsets.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"生成 {len(rows)} 条测试输入 -> {OUT / 'testsets.jsonl'}")
    for r in rows:
        risks = r["snapshot"]["risks"]
        brief = " ".join(f"{CN[c][:2]}:{risks[c]['status'][:1]}/{risks[c]['level'][:2]}" for c in CATS)
        print(f"  {r['test_id']:18s} 金标={r['gold_outcome']}  {brief}")


if __name__ == "__main__":
    main()
