# AI 销售顾问 Agent · Agent B

当前仓库保留 Agent B 的结局预测、策略推演和整合编排代码。

## 目录

```text
src/agent_b/
  strategy/                 # 策略推演（唯一策略引擎）
    snapshot.py
    main_risk.py
    archetypes.py
    templates.py
    validator.py
    pipeline.py
    render.py
    what_if.py
    output_contract.py
    llm/
  outcome/                  # 结局预测
    outcome_agent.py
    schema/
      risk.schema.json
      outcome.schema.json
  integration/              # 结局 + 策略编排
    adapters.py
    orchestrator.py
    contracts.py

  report.py                 # 数据层（PostgreSQL）报告：prediction_strategy
  outcome_agent.py          # 数据层兼容入口（转发 outcome/）
  strategy_agent.py         # 数据层兼容入口（转发 report.py）

api/
  main.py                   # FastAPI 包装

schema/strategy_bundle.schema.json
schema/agent_b_result.schema.json
schema/prediction_strategy.schema.json   # 数据层报告契约
examples/agent_b_request_sample.json
examples/agent_b_api_request_sample.json
examples/agent_b_result_sample.json
examples/what_if_patch_example.json
```

前端联调只需要本文件、两个 Schema 和样例，不需要额外内部文档。
数据库接入见 [DATABASE_ADAPTER.md](DATABASE_ADAPTER.md)。

## 启动 API

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --port 8000
```

接口：

```text
GET  /api/agent-b/health
POST /api/agent-b/generate
POST /api/agent-b/what-if
```

Swagger：`http://localhost:8000/docs`

### 请求

```json
{
  "snapshot": {},
  "options": {
    "use_llm": false,
    "outcome_mode": "rule"
  }
}
```

完整请求样例：`examples/agent_b_api_request_sample.json`。

### 响应

```json
{
  "ok": true,
  "data": {
    "contract_version": "agent_b_result_v1",
    "case_id": "case_demo",
    "seq": 12,
    "outcome": {},
    "strategy": {},
    "validation": {},
    "meta": {}
  }
}
```

完整响应样例：`examples/agent_b_result_sample.json`。

### 错误

```json
{
  "ok": false,
  "error": {
    "code": "INVALID_SNAPSHOT",
    "message": "snapshot.context.stage must be a non-empty string"
  }
}
```

- 422：输入或 patch 不合法；
- 500：内部错误；
- 504：LLM 超时（后续异步任务模式使用）。

前端 CORS 可用 `FRONTEND_ORIGINS` 配置，开发环境默认允许本地地址。

## 快速使用

```python
from src.agent_b.integration import run_agent_b

result = run_agent_b(snapshot, outcome_mode="rule")
result["outcome"]    # 结局预测
result["strategy"]   # StrategyBundle v2
result["validation"] # 两侧是否成功
```

单独生成策略：

```python
from src.agent_b.strategy import generate_strategies_checked

result = generate_strategies_checked(snapshot)
```

单独预测结局：

```python
from src.agent_b.outcome import predict_outcome

outcome = predict_outcome(snapshot)
```

## 输入与输出

- 输入：`RiskSnapshot`，包含五类风险、状态、等级、证据和缺口；
- 策略输出：`strategy_bundle_v2`；
- 结局输出：`outcome_prediction`，标签为赢单/丢单/停滞/暂停/延期；
- 整合输出：`agent_b_result_v1`，包含 `outcome`、`strategy`、`validation`。

## 依赖

```bash
pip install -r requirements.txt
```

策略核心和可选 LLM 层使用标准库；结局模块使用 `jsonschema`；HTTP API 使用 `fastapi` 和 `uvicorn`。

## 数据边界

学生包、训练/测试数据、`outputs/`、本地 baseline、PDF/docx 和 `.env` 均不入库。

## 策略 LLM 可靠性（2026-12）

本轮在**不改变对外接口**的前提下，为策略 LLM 增加了：

- Fact Ledger + claims/citations 校验；
- 可选的语义验证器（`STRATEGY_LLM_VERIFY`）；
- 多采样一致性（`STRATEGY_LLM_SAMPLES`，默认 1）；
- 内部置信度评分，并用现有字段表达；
- 禁用断言/数字/未来 seq/缺口覆盖等更严格的校验；
- LLM 路径默认文件缓存。

对接说明、环境变量、回滚方式和测试结果见
[策略推演优化改动说明](../策略推演优化改动说明.md)。

对外 `strategy_bundle_v2` / `prediction_strategy` 字段未变；
`meta.strategy_llm` 新增可选诊断键，调用方可忽略。
