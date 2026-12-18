# 02 完整源代码与启动说明

## 代码位置

| 模块 | 路径 | 说明 |
|---|---|---|
| Agent A 风险判定 | `src/agentA/` | Python 标准库 HTTP 8787；逐帧风险快照、证据、等级、预算门控 |
| Agent B 结局与策略 | `src/agentB/agentb/` | FastAPI 8000；结局打分、策略模板/LLM 改写、schema 校验 |
| 对话编排 | `src/chat_backend/` | FastAPI 8788；自然语言抽取、落库、卡片 |
| 数据服务 | `src/数据库/` | Python 标准库 HTTP 8790；商机/拜访/重放/计划 |
| 前端 | `src/前端/ai-sales-agent-feat-frontend-web/src/frontend/` | Vue 3 + Vite + Pinia + Element Plus |
| 评测 | `evals/` | 风险、结局、早期、证据、策略指标 |
| 原始数据 | `测试数据/北科大_商机风险诊断_学生包_V3_6+2/` | 老师包，只读 |

本项目为自研代码实现，没有依赖低代码平台。Agent 的 Prompt、阈值、路由规则、策略模板和 schema 都在代码/配置文件中，可视为“工作流配置件”；启动与调用脚本在仓库根目录。

## 环境与依赖

```powershell
# Python 依赖
pip install -r requirements.txt

# 前端依赖
cd src\前端\ai-sales-agent-feat-frontend-web\src\frontend
npm install
```

本机已准备：

- Agent B venv：`src/agentB/agentb/.venv`
- 数据服务/对话编排 venv：`src/数据库/.venv`
- PostgreSQL 二进制与数据：`.pgsql/`、`.pgdata/`，数据库 `sales_agent_dev`
- Node.js / npm
- 模型配置：`runtime/model_config.json`（不入库，含 Key）；变量清单见 `.env.example`

## 模型调用说明

- 模型：DeepSeek `deepseek-flash`，OpenAI 兼容接口；
- 配置优先级：进程环境变量 / `runtime/model_config.json`；
- Agent A 使用 `DEEPSEEK_*`，Agent B 使用 `LLM_*`，对话编排读取共享配置；
- 推理只读 `features.jsonl`；`risk_labels.jsonl` / `outcome_labels.jsonl` 只用于评测；
- 失败重试：5xx / 520–524 重试；402 快速失败；LLM 无结果时有规则/模板回退。

环境变量清单见 [`.env.example`](../../.env.example)。`runtime/model_config.json` 已被 `.gitignore` 排除，仓库不含 API Key。

## 启动

```text
双击 启动全部.bat
```

或：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_all.ps1
```

脚本会依次启动 PostgreSQL、Agent A、Agent B、对话编排、数据服务、前端，并显示：

```text
Open in browser: http://127.0.0.1:5173
```

停止：

```text
停止全部.bat
```

## 配置导出/流程配置件

| 配置 | 文件 |
|---|---|
| 风险分类路由、排除规则、仲裁 | `src/agentA/src/risk_core/risk_router.py` |
| Agent A Prompt 与逐帧判定 | `src/agentA/src/risk_core/risk_agent.py`、`agent_judge.py` |
| 等级规则 | `src/agentA/src/risk_core/level_rule.py` |
| 结局打分 | `src/agentB/agentb/src/agent_b/outcome/` |
| 策略模板/校验 | `src/agentB/agentb/src/agent_b/strategy/` |
| JSON Schema | `src/agentB/agentb/schema/` |
| 评测配置 | `evals/README.md` |

## 测试与复现

```powershell
# Agent A：87 项
cd src\agentA
python -m unittest discover -s tests

# Agent B：18 项
cd src\agentB\agentb
.\.venv\Scripts\python.exe -m unittest discover -s tests

# 评测（需要 Key/余额的部分已标注）
python evals/run_agent_a_all.py --force
python evals/benchmark.py --dir runs/current --json runs/final_certified.json
python evals/strategy_metrics.py
python evals/strategy_metrics.py --llm
python evals/official_compare.py
```

评测结果位于 `evals/results/`；指标定义和口径见 `交付物/04_测试用例与评测报告/评测报告.md`。

## 提交历史与仓库

- 仓库：<https://github.com/wtyjsj/ai-sales-agent>
- 分支：`main`、`Final-agent`
- 基础提交：`582c174`（目录规范、评测结果、技术文档、一键启动）
- 后续交付物文档提交后会继续更新；完整历史可在 GitHub 查看。

## 已知限制

- 仅 6 个训练案例；冻结集不在学生包，泛化未验证；
- 等级规则在训练案例上调过，存在过拟合风险；
- Outcome-only 依赖老师金标风险等级，低于 End-to-end；
- 本地开发版无鉴权、CORS 全开、Key 存本地；
- 策略 LLM 采用率约 50%，校验失败会回退模板。
