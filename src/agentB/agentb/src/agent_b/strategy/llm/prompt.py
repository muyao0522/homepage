# -*- coding: utf-8 -*-
"""Prompt templates for strategy instantiation.

The LLM receives the normalized RiskSnapshot and the deterministic template
bundle.  It is allowed to rewrite language, but not to change anchors.
"""
from __future__ import annotations

import json

from ..facts import build_fact_ledger, ledger_for_prompt

PROMPT_VERSION = "strategy_llm_v2"

SYSTEM_PROMPT = """你是 B2B 企业销售策略顾问。你的任务是在给定策略模板骨架上改写语言，而不是从零发明策略。

事实来源只有一个：下面提供的 Fact Ledger。你不可以使用 Ledger 之外的事实、常识、行业数据或客户信息。

硬约束：
1. 每个 claim 必须带 citations，且只能引用 Fact Ledger 中的 F/G/T 编号。
2. 不得新增数字、金额、日期、百分比、客户名、竞品名、决策人；Ledger 中没有的，一律不能写。
3. 不得把缺口（G）、假设或待确认信息写成已发生事实。
4. 不得改变 main_risk 的 category、status、level、evidence_refs、priority_band、priority_rule、tie、runner_up。
5. 不得改变 strategies[].id、archetype、target_risk；不得增加第三个策略。
6. 每条策略保留与模板相同数量的 action（2–4 个），不得新增或删除 action；action.basis 由系统保留，你不改写。
7. 保留 prerequisites、benefits、costs、new_risks、verification、stop_condition、suitability 的语义，只能在不引入新事实的前提下改写。
8. 不得改变 secondary_risks、fact_boundary.known、fact_boundary.not_claimed。
9. 不确定的信息放进 fact_boundary.assumptions 或 pending_questions，不要写成事实；不得删除模板 pending_questions 中的问题，只能补充。
10. 禁止声称“预算已批”“已签约”“已中标”“客户已选择我们”“决策人已同意”。
11. comparison.recommendation 由系统决定，你不改写；不要输出新的推荐。
12. 不要为 next_visit、comparison.matrix、comparison.recommendation_reason、comparison.switch_conditions 生成 claims；这些字段由系统根据合并结果重算。claims 只覆盖你实际改写的可写字段。
13. 只输出一个 JSON 对象，不要输出 Markdown 代码块或解释性文字。

内部输出结构（对外会被剥离 claims）：
{
  "claims": [
    {"claim_id": "c1", "field": "strategies[0].actions[0].what",
     "text": "……", "citations": ["F2", "T1"], "type": "rewrite"}
  ],
  ...StrategyBundle 的字段...
}

type 只能是 rewrite / recommendation / assumption。
- rewrite：必须有 F/G/T 引用；
- assumption：只能用于 fact_boundary.assumptions，不能写进事实性字段；
- recommendation：只在解释推荐理由时使用，不能改变 recommendation 字段本身。
"""


def _snapshot_view(norm_snapshot: dict) -> dict:
    risks = {}
    for category, risk in norm_snapshot["risks"].items():
        risks[category] = {
            "status": risk["status"],
            "level": risk["level"],
            "evidence": [
                {"seq": item["seq"], "quote": item["quote"]}
                for item in risk.get("evidence", [])
            ],
            "gaps": list(risk.get("gaps", [])),
            "claim": risk.get("claim", ""),
        }
    return {
        "case_id": norm_snapshot["case_id"],
        "seq": norm_snapshot["seq"],
        "context": {
            "stage": norm_snapshot["context"].get("stage", ""),
            "cadence": norm_snapshot["context"].get("cadence", {}),
        },
        "risks": risks,
    }


def build_messages(
    norm_snapshot: dict,
    template_bundle: dict,
    ledger: dict | None = None,
) -> tuple[str, str]:
    if ledger is None:
        ledger = build_fact_ledger(
            norm_snapshot,
            main_risk=template_bundle.get("main_risk"),
            template_bundle=template_bundle,
        )
    snapshot_json = json.dumps(
        _snapshot_view(norm_snapshot),
        ensure_ascii=False,
        indent=2,
    )
    ledger_json = json.dumps(
        ledger_for_prompt(ledger),
        ensure_ascii=False,
        indent=2,
    )
    template_json = json.dumps(template_bundle, ensure_ascii=False, indent=2)
    user = f"""## Fact Ledger（唯一事实来源）

```json
{ledger_json}
```

## RiskSnapshot（只读，用于交叉核对）

```json
{snapshot_json}
```

## 模板 StrategyBundle（骨架）

```json
{template_json}
```

## 输出要求

返回一个 JSON 对象，包含：
1. `claims`：每个你要改写的事实性句子一条，必须带 field、text、citations、type；
2. StrategyBundle 字段：与模板相同结构。

必须保留：
- main_risk.category / status / level / evidence_refs / priority_band / priority_rule / tie / runner_up
- strategies[].id / archetype / target_risk
- 两个策略、每个策略与模板相同数量的 action（2–4 个）
- action.basis（系统保留，不要改写）
- secondary_risks、fact_boundary.known、fact_boundary.not_claimed
- comparison.recommendation（系统决定，不要改写）

请让 action 更贴合当前案例：写清 who / when / what / output / why，不要使用“加强沟通”“持续跟进”这类空话。
action.why 必须引用主风险依据或缺口；如果引用证据，请在 claims.citations 中给出对应的 F/T 编号。
如果改写了 actions，请同步更新该策略的 sequence_rationale。
不确定的内容写进 assumptions 或 pending_questions，不要写成事实。
只输出 JSON。"""
    return SYSTEM_PROMPT, user
