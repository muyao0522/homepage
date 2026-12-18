# 数据库接入（Agent B 侧）

对端交付包：`数据库/ai-sales-agent-codex-team-delivery`，其数据层直接按模块名导入：

```python
from agent_b.outcome_agent import LLMError, validate_risk_snapshot
from agent_b.strategy_agent import generate_prediction_strategy_report
```

报告契约：`schema/prediction_strategy.schema.json`（已随本包复制到 `agentB/agentb/schema/`）。

## 1. 本次新增

| 文件 | 作用 |
| --- | --- |
| `src/agent_b/report.py` | v2 策略包 → 数据层报告的裁剪器（结局、主风险、其余风险处置、A/B 八问、反例检测、FactGuard） |
| `src/agent_b/outcome_agent.py` | 兼容入口，转发 `outcome/outcome_agent.py` 的 `predict_outcome` / `validate_risk_snapshot` / `LLMError` / `VERSION` |
| `src/agent_b/strategy_agent.py` | 兼容入口，转发 `report.py` |
| `schema/prediction_strategy.schema.json` | 数据层报告契约（从交付包复制） |
| `tests/test_report.py` | 6 项出口测试（schema、字段、反例、FactGuard、内置案例） |

判定逻辑没有重写：报告里的 `outcome` 仍由 `predict_outcome` 生成，`primary_risk` 与
`strategies` 仍来自 `generate_strategies_checked`（strategy_bundle_v2），只是字段做了裁剪。

## 2. 字段映射

| 报告字段 | 来源 |
| --- | --- |
| `outcome` | `outcome.predict_outcome()`，与 v2 完全一致 |
| `primary_risk` | `bundle.main_risk`（业务规则表选出的主风险）+ 快照里的 `gaps` |
| `other_risks_disposition` | 其余四类按 `status/level` 推导：present+高 → 并行；present/uncertain → 监控；其余 → 暂缓 |
| `strategies[].title` | 策略 `name`（原型名） |
| `target_role` / `action_1_2w` / `what_first` | 首条动作的 `who` / `when`+`what` / `why` |
| `which_path` | 策略名 + `suitability` |
| `preconditions` / `expected_gain` / `cost` | `prerequisites` / `benefits`+`benefit_metrics` / `costs` |
| `new_risks` / `validation_signal` / `stop_loss` | `new_risks` / `verification` / `stop_condition` |
| `strategy_source` | `template` 或 `template+llm`（LLM 是否真正生效） |
| `anti_pattern_check` | 两条策略原型不同 + 表述相似度 < 0.70 |
| `fact_guard` | 扫描禁用断言（预算已批、已签约等） |

## 3. 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `OUTCOME_MODE` | `rule` | 与数据层一致；`hybrid` 需要 `LLM_API_KEY` |
| `STRATEGY_USE_LLM` | `0` | 设为 `1` 才调用模型改写策略；无 key 时自动回退模板 |
| `LLM_*` | 空 | 与原有 `.env` 一致，只放后端 |

数据层在两个入口都显式设置 `OUTCOME_MODE=rule`、`STRATEGY_USE_LLM=0`，因此无密钥也能跑通落库。

## 4. 怎么接

数据层要求 `agent_b` 包可导入。本仓库位于 `agentB/agentb/src/`，二选一：

```powershell
# 方式一：临时 PYTHONPATH
$env:PYTHONPATH = "C:\Users\Muyao\Desktop\sale_agent\agentB\agentb\src"

# 方式二：把两个入口文件复制/软链到数据层的 agent_b/（保留其目录结构）
```

依赖：`jsonschema`（已有 `requirements.txt`）。

## 5. 已验证

- 本仓库 `python -m unittest discover -s tests`：6 项通过；
- 用**交付包自带的校验器** `agent_b.strategy_agent.validate_prediction_strategy_report`
  验收本包生成的报告：自建商机 2 份 + 内置案例 24 份，**全部通过**（含反例检测与 FactGuard）；
- 报告对内置 8 个案例、`strategy_bundle_v2` 全量字段均可用，未改动原 v2 接口。
