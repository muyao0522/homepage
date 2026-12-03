# -*- coding: utf-8 -*-
"""Prompt templates for strategy instantiation.

The LLM receives the normalized RiskSnapshot and the deterministic template
bundle.  It is allowed to rewrite language, but not to change anchors.
"""
from __future__ import annotations

import json

PROMPT_VERSION = "strategy_llm_v1"

SYSTEM_PROMPT = """你是 B2B 企业销售策略顾问。你的任务是把给定的策略模板改写得更贴合当前商机，而不是从零发明策略。

硬约束：
1. 只能使用 RiskSnapshot 中的事实。不得编造预算、金额、日期、审批结论、客户态度或竞品进展。
2. 不得改变 main_risk 的 category、status、level、evidence_refs。
3. 不得改变 strategies[].id、archetype、target_risk；不得增加第三个策略。
4. 每条策略保留与模板相同数量的 action（2–4 个），每个 action 必须含 when、who、what、output；不得新增或删除 action。
5. 保留 prerequisites、benefits、costs、new_risks、verification、stop_condition、suitability。
6. 不得改变 secondary_risks、fact_boundary.known、fact_boundary.not_claimed。
7. 不确定的信息放进 assumptions 或 pending_questions，不要写成事实；不得删除模板 pending_questions 中的问题，只能补充。
8. 禁止声称“预算已批”“已签约”“客户已选择我们”“决策人已同意”。
9. 只输出一个 JSON 对象，不要输出 Markdown 代码块或解释性文字。

你可以在以下字段上改写：
- main_risk.reason、main_risk.why_main、main_risk.why_not_runner_up
- strategies[].name、actions（含 why，但 basis 由系统保留）、sequence_rationale、prerequisites、benefits、costs、new_risks、verification、stop_condition、suitability
- comparison.why_not_other、comparison.recommendation
- pending_questions、fact_boundary.assumptions

comparison.matrix、comparison.recommendation_reason、comparison.switch_conditions 和 next_visit
会由系统根据合并后的策略重算；你可以不写，写了也会被覆盖。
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


def build_messages(norm_snapshot: dict, template_bundle: dict) -> tuple[str, str]:
    snapshot_json = json.dumps(
        _snapshot_view(norm_snapshot),
        ensure_ascii=False,
        indent=2,
    )
    template_json = json.dumps(template_bundle, ensure_ascii=False, indent=2)
    user = f"""## RiskSnapshot

```json
{snapshot_json}
```

## 模板 StrategyBundle

```json
{template_json}
```

## 输出要求

返回与模板相同结构的 JSON 对象。你可以改写上面列出的语言字段，但必须保留：
- main_risk.category / status / level / evidence_refs
- strategies[].id / archetype / target_risk
- 两个策略、每个策略与模板相同数量的 action（2–4 个）
- secondary_risks、fact_boundary.known、fact_boundary.not_claimed

请让 action 更贴合当前案例：写清 who / when / what / output / why，不要使用“加强沟通”“持续跟进”这类空话。
action.why 要引用主风险依据或缺口；action.basis 由系统保留，不要改写。
如果改写了 actions，请同步更新该策略的 sequence_rationale，说明“先做什么、再做什么、为什么”。
不确定的内容写进 assumptions 或 pending_questions。
只输出 JSON。"""
    return SYSTEM_PROMPT, user
