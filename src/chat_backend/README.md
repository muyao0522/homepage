# 对话编排后端（8788）

新前端的 `/chat` 页面通过本服务完成：会话/消息持久化、自由文本抽取、写入商机/拜访、调用 Agent A/B 并返回卡片。

## 启动

```powershell
cd chat_backend
..\数据库\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8788
```

依赖：FastAPI / uvicorn / python-multipart / psycopg（已安装在 `数据库/.venv`）。

## 依赖服务

| 服务 | 端口 | 用途 |
|---|---|---|
| PostgreSQL | 5432 | chat_sessions / chat_messages |
| 数据服务 | 8790 | 商机/拜访/分析 |
| Agent A | 8787 | 风险判定 |
| Agent B | 8000 | 结局/策略（数据服务内部调用） |

## 环境变量

- `DB_API_URL`（默认 http://127.0.0.1:8790）
- `PGHOST / PGPORT / PGUSER / PGPASSWORD / PGDATABASE`
- `SALE_AGENT_MODEL_CONFIG`：默认 `runtime/model_config.json`，用于自由文本抽取的 LLM；没有 Key 时自动退回规则抽取。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/chat/health` | 健康检查 |
| GET | `/api/chat/sessions` | 会话列表 |
| POST | `/api/chat/sessions` | 新建会话 |
| GET | `/api/chat/sessions/{id}` | 会话 + 消息 |
| PATCH | `/api/chat/sessions/{id}` | 改标题 / 绑定商机 / 置顶 |
| DELETE | `/api/chat/sessions/{id}` | 删除会话 |
| DELETE | `/api/chat/sessions/{id}/messages` | 清空消息 |
| POST | `/api/chat/sessions/{id}/messages` | 发送一句话，返回完整消息列表 |
| POST | `/api/chat/sessions/{id}/upload` | 上传 features.jsonl |

## 处理流程

```
用户一句话
→ LLM 抽取草稿（无 Key 时规则兜底）
→ 信息不足：澄清卡，不落库
→ 新建商机 / 追加拜访：写数据服务
→ 数据服务调用 Agent A/B
→ 返回抽取卡 + 风险卡 + 结局卡 + 通知卡
```
