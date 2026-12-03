# 对话编排后端（FastAPI）

把用户在对话里的一句话解析成「新建商机 / 追加拜访」，自动填写 Agent A 需要的 `FeatureRecord`，调用 Agent A 风险诊断与 Agent B 结局预测，落库后把卡片消息返回给前端。

## 技术栈

- Python 3.11+（开发环境 3.13.9）
- FastAPI + uvicorn
- httpx（调用 Agent A/B）
- SQLite（标准库 `sqlite3`，无需额外服务）

## 目录

```
src/backend/
├── app/
│   ├── main.py       # FastAPI 路由与错误包装
│   ├── service.py    # 会话/消息/商机/拜访/快照编排流程
│   ├── extractor.py  # 规则抽取：意图、字段、阶段、证据
│   ├── agents.py     # Agent A/B HTTP 调用与本地兜底
│   └── db.py         # SQLite 初始化与连接
├── tests/test_api.py # 端到端接口测试
└── requirements.txt
```

## 启动

```bash
cd src/backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8788
```

健康检查：`GET http://127.0.0.1:8788/api/chat/health`

数据库默认写入 `src/backend/data/chat.db`（首次启动自动建表）。

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `CHAT_DB_PATH` | `src/backend/data/chat.db` | SQLite 文件路径 |
| `CHAT_USE_AGENTS` | `true` | 是否调用 Agent A/B；`false` 时全部走本地兜底 |
| `AGENT_A_BASE_URL` | `http://127.0.0.1:8787` | Agent A 服务地址 |
| `AGENT_B_BASE_URL` | `http://127.0.0.1:8787` | Agent B 服务地址 |
| `AGENT_TIMEOUT` | `65` | 调用 Agent 的超时秒数 |
| `CHAT_EXTRACTOR` | `auto` | 抽取方式：`auto`（有 Key 走 LLM）/ `llm` / `rules` |
| `CHAT_LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI-compatible 地址 |
| `CHAT_LLM_MODEL` | `deepseek-chat` | 模型名 |
| `CHAT_LLM_API_KEY` | 空 | 模型 Key，只放后端 `.env` |
| `CHAT_LLM_TIMEOUT` | `30` | 模型调用超时秒数 |

也兼容仓库根 `.env` 中的 `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY`。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/chat/health` | 健康检查与当前 Agent 配置 |
| POST | `/api/chat/sessions` | 新建会话 `{ title }` |
| GET | `/api/chat/sessions` | 会话列表 |
| GET | `/api/chat/sessions/{id}` | 会话详情 + 全部消息 |
| PATCH | `/api/chat/sessions/{id}` | 改标题 / 绑定商机 / 置顶 |
| DELETE | `/api/chat/sessions/{id}` | 删除会话 |
| GET | `/api/chat/sessions/{id}/messages` | 消息列表 |
| DELETE | `/api/chat/sessions/{id}/messages` | 清空消息 |
| POST | `/api/chat/sessions/{id}/messages` | 发送消息 `{ text, clientMessageId }` |
| GET | `/api/chat/cases` | 对话产生的商机列表（`custom_db_`） |
| GET | `/api/chat/cases/{caseId}/features` | 该商机的拜访轨迹 |
| GET | `/api/chat/cases/{caseId}/snapshots?seq=` | 风险快照（可选按 seq 取单条） |

错误统一返回 `{"error": {"code", "message", "details"}}`。

## 处理流程

1. 按 `session + clientMessageId` 幂等去重，重复请求直接返回当前会话。
2. 自由文本抽取：优先调用 LLM 输出结构化 JSON，失败或未配置 Key 时回退规则抽取；证据必须是用户原话。
3. 意图为「追加拜访」时优先使用会话已绑定商机或模型指定的 `targetCaseId`，否则按商机名/客户匹配；无法唯一确定时返回澄清卡。
4. 必填信息不足、模型置信度低或指向不明时返回抽取卡 + 澄清卡，不写库。
5. 新建商机生成 `custom_db_YYYYMMDD_xxxx`；追加拜访取最新 `seq + 1`，并接在该商机最新拜访之后。
6. 调用 Agent A 生成风险快照；失败时用本地兜底快照。
7. 调用 Agent B 生成结局；失败时用本地规则兜底。
8. 落库拜访、快照、结局，并追加抽取卡、风险卡、结局卡、通知卡。

`clientMessageId` 建议由前端生成（如 UUID），用于重试时避免重复写入。

## 自由文本抽取（LLM）

- 默认 `CHAT_EXTRACTOR=auto`：配置了 `CHAT_LLM_API_KEY` 就启用 LLM，否则用规则。
- 模型会拿到：本次原话、当前阶段、会话已绑定商机、最近 20 个候选商机、最近 8 条对话。
- 模型必须返回 JSON；后端会校验字段白名单，并丢弃证据不在原话中的 `changes`。
- 置信度低、或无法判断是哪个已有商机时，会先出澄清卡，不会直接写库。
- 超时、限流、返回非 JSON 时自动回退规则抽取，接口不会报错。
- 模型 Key 只在后端 `.env`，不会下发到前端，也不会进入日志与构建产物。

```bash
# src/backend/.env
CHAT_EXTRACTOR=auto
CHAT_LLM_BASE_URL=https://api.deepseek.com/v1
CHAT_LLM_MODEL=deepseek-chat
CHAT_LLM_API_KEY=sk-...
```

## 测试

```bash
cd src/backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试使用临时数据库并设置 `CHAT_USE_AGENTS=false`，覆盖新建商机 → 追加拜访 → 列表/轨迹/快照的完整链路。

## 与前端联调

前端在 `src/frontend`：

```bash
# .env.local（或启动时注入）
VITE_USE_CHAT_BACKEND=true
VITE_CHAT_BACKEND_TARGET=http://127.0.0.1:8788
```

Vite 会把 `/api/chat` 代理到 8788。关闭开关时前端仍走 M1 的本地 Mock 流程。

> 当前 Agent A 对对话生成的 `custom_db_` 案例可能返回 404/501，后端会自动回退到本地兜底快照；真实联调时需确认 Agent A 是否接受该 ID 前缀。
