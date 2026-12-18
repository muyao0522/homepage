# 05 技术设计与使用文档

> 本目录只保留技术设计与使用文档；启动脚本、依赖和环境变量模板在 `交付物/02_完整源代码与启动说明/`。

## 文档清单

- [项目技术文档.docx](项目技术文档.docx)
- [项目技术文档.md](项目技术文档.md)
- [使用说明.md](使用说明.md)（根目录 README 的使用说明）
- [拓扑图.png](拓扑图.png)

项目技术文档包含：架构与数据流、技术选型、数据契约、Agent A/B 实现、数据库/前端、官方口径、安全与局限、25 个答辩问答、3 分钟汇报提纲。

## 架构概览

```text
Vue 3 前端（5173）
  ├── /api       → Agent A（8787）
  ├── /api/agent-b → Agent B（8000）
  ├── /api/chat  → 对话编排（8788）
  └── /db-api    → 数据服务（8790，重写 /api）
                         │
                         ├── PostgreSQL（5432，sales_agent_dev）
                         ├── Agent A（风险快照）
                         └── Agent B（结局/策略）
```

数据流：用户输入/上传 → 对话抽取并落事件 → 数据服务调 Agent A 生成风险快照 → 调 Agent B 生成结局和策略 → 快照/预测/策略落库 → 前端展示。编辑/删除拜访后，数据服务删除分析并按 seq 重放事件，保证可复现。

## 技术选型理由

| 选择 | 理由 |
|---|---|
| Agent A 标准库 HTTP | 无额外依赖、易部署、适合逐帧低复杂度服务 |
| Agent B FastAPI | Pydantic/schema 校验、自动文档、适合结局/策略接口 |
| PostgreSQL + JSONB | 事件源 + 文档结构兼得；支持重放与版本 |
| Vue 3 + Element Plus | 快速搭建对话、表单、图表和多页面 |
| DeepSeek `deepseek-flash` | OpenAI 兼容、成本/延迟适合逐帧判定 |
| 规则/模板兜底 | 控制 LLM 不可用/校验失败时的可用性，避免空策略 |

## 模块分工（按代码）

- Agent A：`src/agentA/src/risk_core/`（路由、逐帧判定、等级、预算门控、证据守卫）；
- Agent B：`src/agentB/agentb/src/agent_b/`（outcome / strategy / integration）；
- 数据库与数据服务：`src/数据库/ai-sales-agent-codex-team-delivery/database/`；
- 对话编排：`src/chat_backend/app/`；
- 前端：`src/前端/ai-sales-agent-feat-frontend-web/src/frontend/`；
- 评测：`evals/`。

## 使用说明

1. 启动：双击项目根目录 `启动全部.bat`（或 `交付物/02_完整源代码与启动说明/start_all.bat`，也可直接双击根目录脚本），等待窗口显示 `http://127.0.0.1:5173`；
2. 对话页输入商机或追加拜访；也支持上传 features JSON/JSONL（最多 20 帧）；
3. 查看风险、证据、结局、策略、情境复测与拜访计划；
4. 停止：双击 `停止全部.bat`；
5. 日志：`.run\logs\`；进程号：`.run\pids.txt`。

启动脚本、`requirements.txt` 和 `.env.example` 在 `交付物/02_完整源代码与启动说明/` 中。详细操作、接口和字段见技术文档及 `交付物/03_结构化输入输出与数据字典/数据字典.md`。

## 安全与局限

- **安全**：本地开发版，无登录鉴权、CORS 全开、API Key 存在本地 `runtime/model_config.json`（gitignored）；不要直接暴露公网；生产化需要加鉴权、HTTPS、密钥托管、请求限流和日志脱敏；
- **数据**：仅 6 个训练案例；冻结集不在学生包；推理只读 features，金标只用于评测；
- **结论边界**：Outcome-only 依赖老师金标等级，低于 End-to-end；等级规则存在训练集过拟合风险；竞争类 FP 部分来自标签冲突；
- **模型**：LLM 有成本/延迟；策略 LLM 校验失败会自动回退模板；无模型配置时部分能力不可用。
