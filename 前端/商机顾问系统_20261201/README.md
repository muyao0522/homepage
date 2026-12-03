# 商机顾问系统 · 交付包（2026-12-01）

本包包含：

- `frontend/`：Vue 3 前端（含对话窗口、导入/分析/详情页）
- `backend/`：FastAPI 对话编排后端（端口 8788，SQLite 落库）
- `docs/`：前端项目规划文档

## 环境要求

- Node.js ≥ 20.19（Vite 8）
- Python ≥ 3.11（开发环境 3.13）

## 1. 运行前端（默认本地 Mock，无需后端）

```powershell
cd frontend
npm install
npm run dev
```

打开 http://127.0.0.1:5173 。默认走本地 Mock，可直接体验页面与对话流程。

## 2. 运行对话编排后端（可选，推荐）

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8788
```

健康检查：http://127.0.0.1:8788/api/chat/health

## 3. 让前端对话走后端

在 `frontend/.env.local` 写入：

```ini
VITE_USE_CHAT_BACKEND=true
VITE_CHAT_BACKEND_TARGET=http://127.0.0.1:8788
```

重启前端，进入 `/chat`。示例输入：

- 新建商机：`商机：北科大EBG智慧校园，客户：北科大，今天拜访，预算50万已批复，决策人张总认可方案`
- 追加拜访：`给这个商机补充拜访，客户反馈预算冻结，竞品报价更低`

## 4. 可选：接入大模型做自由文本抽取

在 `backend/.env` 中填写（只在后端保存 Key，不要提交）：

```ini
CHAT_EXTRACTOR=auto
CHAT_LLM_BASE_URL=https://api.deepseek.com/v1
CHAT_LLM_MODEL=deepseek-chat
CHAT_LLM_API_KEY=sk-你的Key
```

不填 Key 时自动用规则抽取；模型超时或返回异常也会回退规则，不影响使用。

## 验证

```powershell
# 后端测试
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 前端检查与构建
cd frontend
npm run ci
```

## 说明与限制

- 未包含 Agent A/B 服务（默认 8787）。未启动时，后端会用本地兜底生成风险与结局，卡片上会标记“本地兜底”。
- 未开启后端对话时，前端继续使用本地 Mock 流程。
- 对话产生的商机（`custom_db_`）详情页目前由前端本地分析展示；后端已提供快照接口，后续统一口径。
- 官方案例只读；对话内暂不支持修改/删除拜访，修改删除仍走详情页。
- 数据库默认在 `backend/data/chat.db`，首次启动自动创建。
