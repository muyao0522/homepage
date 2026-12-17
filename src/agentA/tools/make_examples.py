# -*- coding: utf-8 -*-
"""生成示例集（输入 + 期望输出 + 说明文档）。

输入取自训练集原文；输出的 status/level/evidence/gaps 取自训练集金标，
`claim` 由本脚本补写（金标里没有 claim 字段）。

    python -m tools.make_examples
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sale_paths import TRAIN as PKG  # noqa: E402

CATS = ["budget", "decision_chain", "competition", "timeline", "relationship"]
LABEL_CN = {
    "budget": "预算",
    "decision_chain": "决策链",
    "competition": "竞争",
    "timeline": "时间进度",
    "relationship": "客户关系",
}

CASES = [
    ("case_01", 1),
    ("case_01", 7),
    ("case_01", 10),
    ("case_01", 43),
    ("case_02", 32),
    ("case_05", 30),
]

CLAIMS: Dict[tuple, Dict[str, str]] = {
    ("case_01", 1): {
        "budget": "首访只涉及需求痛点与发起主体，预算额度、审批层级、上会时间都未出现，判为待确认。",
        "decision_chain": "仅接触到叶工等执行侧角色，最终决策人与评审节点均未出现，决策链判为待确认。",
        "competition": "首访未出现任何竞品信息。",
        "timeline": "首访未提出时间节点要求。",
        "relationship": "首访为需求澄清，暂无关系强度变化信号。",
    },
    ("case_01", 7): {
        "budget": "本次变化是验收方式（两层验收、三方会签），属技术安排，不涉及资金，预算维持待确认。",
        "decision_chain": "验收方式涉及 IT、中央研究院、信息安全三方会签，评审角色增多，但拍板人仍未出现，维持待确认。",
        "competition": "本次为验收安排，未涉及竞品。",
        "timeline": "验收方式不含时间节点，进度无新证据。",
        "relationship": "本次无关系类信号。",
    },
    ("case_01", 10): {
        "budget": "本期无预算信息，额度与批复时间仍未知。",
        "decision_chain": "关键干系人表态支持，但同时强调别搞成 IT 自嗨、要让研发真正用起来，属有条件的技术认可；最终决策人与评审节点仍未出现。",
        "competition": "本期无竞品信息。",
        "timeline": "本期无节点变化。",
        "relationship": "本期无关系信号。",
    },
    ("case_01", 43): {
        "budget": "预算仍无额度与批复时间，维持待确认。",
        "decision_chain": "决策链风险自 seq 10 起持续：关键干系人只是有条件支持，拍板人始终未出现，本次无新变化。",
        "competition": "竞品风险自 seq 32 起持续：已明确对比竞品方案并预判竞争风险，本期无新增信息。",
        "timeline": "本期无时间节点信息。",
        "relationship": "本期无关系信号。",
    },
    ("case_02", 32): {
        "budget": "自 seq 28 给出报价区间后，预算归属与审批层级仍不明确，风险随商机整体等级升至 critical。",
        "decision_chain": "拍板人自 seq 10 起始终未出现，仅有执行岗的条件式支持，决策链风险持续。",
        "competition": "本次明确对比竞品方案并预判竞争风险，竞品已进入评估。",
        "timeline": "本期无节点信息。",
        "relationship": "本期无关系信号。",
    },
    ("case_05", 30): {
        "budget": "本期无预算信息，额度与批复时间仍未知。",
        "decision_chain": "决策链风险自 seq 10 起持续，拍板人仍未出现。",
        "competition": "本期无竞品信息。",
        "timeline": "本期无节点变化。",
        "relationship": "原对接人叶知秋调岗、不再负责本项目，新负责人不熟悉项目且态度观望，推动力出现断档。",
    },
}

NOTES = {
    ("case_01", 1): (
        "冷启动样例。首访只有需求层面的两条变化，五类风险里两类「待确认」、三类「明确没有」。",
        [
            "`uncertain` 不是「没问题」，而是「现在还不能判」——`gaps` 必须写清缺什么。",
            "`level` 是快照级的：本帧整体等级为 medium，所以 present/uncertain 的预算与决策链都是 medium；absent 的三类恒为 low。",
        ],
    ),
    ("case_01", 7): (
        "技术变化 ≠ 业务风险。本条 change 是 `acceptance.mode`（验收方式），属技术安排，五类风险状态都没有因此改变。",
        [
            "速查表明确：技术验证、集成、架构、数据安全合规都不算五类业务风险。",
            "但技术变化可以作为「决策链」的旁证：三方会签说明评审角色变多，所以这里决策链仍是 uncertain 而不是 absent。",
        ],
    ),
    ("case_01", 10): (
        "决策链首次 present。证据是客户「支持但要避免 IT 自嗨」——这是**有条件的技术认可**，不是拍板。",
        [
            "`present` 不等于「风险很大」：本帧等级仍是 low。",
            "证据必须逐字引用 `changes[].evidence`，且 `evidence.seq` 写它真正所在的 seq。",
        ],
    ),
    ("case_01", 43): (
        "空变化帧。`changes` 为空，但风险并没有消失：决策链证据来自 seq 10，竞争证据来自 seq 32。",
        [
            "证据是**累计池**：处理第 43 帧时，可以用第 10、32 帧的原文。",
            "17/354 条 seq 的 changes 为空，不能因为「本期没变化」就把风险改成 absent。",
            "`onset_seq` 记录风险首次出现的 seq（金标里有，提交非必填）。",
        ],
    ),
    ("case_02", 32): (
        "多类同时 present + 等级 critical。本条 change 只涉及竞争，但预算与决策链的风险由更早的证据支撑。",
        [
            "三类 present 共用同一个 level（critical），再次印证等级是快照级的。",
            "同一个 seq 的 present 证据可以来自不同历史帧（28、10、32）。",
        ],
    ),
    ("case_05", 30): (
        "最弱类（客户关系）首次 present，也是**标签噪声**的典型：真正的信号在 `new` 字段里（叶知秋调岗、新负责人观望），"
        "而这条 change 挂的 `evidence` 却是「建议验证模式并明确验证范围与标准」。",
        [
            "证据只能引用 `changes[].evidence`，所以这里引用的原句本身信息量很低。",
            "要判对这一类，必须读 `field=attitudes` 的 `new` 结构值，而不能只扫 `evidence` 文本。",
            "关系类在训练集里只有 case_05 的 18 个快照 present，是全数据最难的一类。",
        ],
    ),
}


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main() -> None:
    feats: Dict[tuple, Dict[str, Any]] = {}
    labels: Dict[tuple, Dict[str, Any]] = {}
    for case_dir in sorted(PKG.glob("case_*")):
        for row in read_jsonl(case_dir / "features.jsonl"):
            feats[(row["case_id"], row["seq"])] = row
        for row in read_jsonl(case_dir / "risk_labels.jsonl"):
            labels[(row["case_id"], row["seq"])] = row

    inputs, expected, sections = [], [], []
    for case_id, seq in CASES:
        key = (case_id, seq)
        f, lab = feats[key], labels[key]
        inputs.append(f)

        risks = {}
        for cat in CATS:
            src = lab["risks"][cat]
            risks[cat] = {
                "status": src["status"],
                "level": src["level"],
                "claim": CLAIMS[key][cat],
                "evidence": src["evidence"],
                "gaps": src["gaps"],
            }
        out = {
            "case_id": case_id,
            "seq": seq,
            "context": {"stage": f["stage_after"], "cadence": f["cadence"]},
            "risks": risks,
        }
        expected.append(out)

        title, points = NOTES[key]
        rows = "\n".join(
            f"| `{c['field']}` | {c.get('label','')} | {_brief(c.get('new'))} | `{(c.get('evidence') or '')[:40]}` |"
            for c in f["changes"]
        ) or "| — | — | （本条无变化） | — |"
        present = [c for c in CATS if risks[c]["status"] == "present"]
        sections.append(
            f"""## 例 {len(sections) + 1}：`{case_id}` / seq {seq}

**看点**：{title}

**输入**（`features.jsonl` 的一行，此处只列关键字段）

| 字段 | 说明 |
|---|---|
| `stage_after` | {f['stage_after']}（stage_changed={str(f['stage_changed']).lower()}） |
| `cadence` | 距上次变化 {f['cadence']['days_since_last_change']} 天 / 距首次 {f['cadence']['days_since_first']} 天 |

| change.field | label | new | evidence（前 40 字） |
|---|---|---|---|
{rows}

**输出**（`risk_predictions.jsonl` 的一行）

```json
{json.dumps(out, ensure_ascii=False, indent=2)}
```

**判读要点**

""" + "\n".join(f"{i + 1}. {p}" for i, p in enumerate(points)) + f"""

> 本帧 present 类别：{'、'.join(LABEL_CN[c] for c in present) if present else '无'}；整体等级：{risks[CATS[0]]['level']}。

---
"""
        )

    (ROOT / "examples").mkdir(exist_ok=True)
    with (ROOT / "examples" / "demo_inputs.jsonl").open("w", encoding="utf-8") as fh:
        for row in inputs:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (ROOT / "examples" / "demo_expected.jsonl").open("w", encoding="utf-8") as fh:
        for row in expected:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    header = """# 风险判定 · 示例集

> 输入取自训练集原文；输出的 `status / level / evidence / gaps` 取自训练集**金标**，
> `claim` 由本仓库补写（金标没有 claim 字段）。
> 生成脚本：`python -m tools.make_examples`；文件：`examples/demo_inputs.jsonl`、`examples/demo_expected.jsonl`。
>
> 六个例子分别覆盖：冷启动 / 技术变化不算风险 / 有条件支持 / 空变化帧 / 多类同时 present / 最弱类与标签噪声。

---

"""
    (ROOT / "docs" / "03_示例集.md").write_text(header + "\n".join(sections), encoding="utf-8")
    print(f"写好：examples/demo_inputs.jsonl（{len(inputs)} 行）")
    print(f"写好：examples/demo_expected.jsonl（{len(expected)} 行）")
    print("写好：docs/03_示例集.md")


def _brief(v: Any) -> str:
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    return s[:60] + ("…" if len(s) > 60 else "")


if __name__ == "__main__":
    main()
