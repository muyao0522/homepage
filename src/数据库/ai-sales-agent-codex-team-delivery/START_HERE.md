# 销售顾问 Agent 团队启动指南

## 1. 获取代码并准备环境

交付分支推送后，有仓库权限的同学可以在 PowerShell 运行：

```powershell
git clone --branch codex/team-delivery https://github.com/wtyjsj/ai-sales-agent.git ai-sales-agent
cd ai-sales-agent
```

还需要 Python、Node.js/npm 和 PostgreSQL。已验证的本机组合是 Python 3.13、Node.js 22、PostgreSQL 18。根目录包含 Agent A、Python 后端、数据库迁移与八个案例的原始输入。前端目录是 `src/frontend`。

| 目录 | 内容 |
| --- | --- |
| `agent A/` | Agent A 接口、风险识别与历史上下文 |
| `agent_b/` | Agent B 的结局预测和策略生成 |
| `database/` | PostgreSQL 建表、批量导入、业务接口和恢复逻辑 |
| `src/frontend/` | Vue 前端 |
| `schema/` | 跟进、风险、结局与策略的数据契约 |
| `01_训练集/`、`02_学生测试集/` | 八个案例的原始跟进 |
| `tests/` | Agent A 接口测试 |

学生包原有的命令行评测脚本保留在根目录，便于按原命令运行。

## 2. 初始化数据库

在 pgAdmin 连接本机 PostgreSQL。在左侧右键 **Databases → Create → Database**，创建 `sales_agent_dev`。开发服务默认连接 `localhost:5432`，用户名为 `postgres`，使用你本机设置的密码。

回到仓库根目录，执行：

```powershell
python -m pip install -r requirements.txt
python -m database.import_opportunities --init-db
```

第二条命令会提示输入 PostgreSQL 密码，终端输入时不显示字符。它会依次执行五个建表脚本并导入 **8 个内置商机、458 条拜访**，同时回填对应的风险、结局和策略。重复导入会复用已有的完整分析。历史回填使用随仓库交付的风险判定、结局规则和策略模板。

## 3. 启动三个服务

分别开三个 PowerShell 窗口，从同一仓库根目录开始。三个窗口在使用期间都要保持运行。

**窗口一 · Agent A**

```powershell
python "agent A/app/api_server.py" --host 127.0.0.1 --port 8787
```

**窗口二 · Python 后端**

```powershell
python -m database.history_api --agent-a-url http://127.0.0.1:8787
```

输入 PostgreSQL 密码。看到历史查询地址后，后端在 `127.0.0.1:8790` 提供接口。

**窗口三 · Vue 前端**

```powershell
cd src/frontend
npm ci
$env:VITE_USE_MOCK = 'true'
$env:VITE_HISTORY_API_TARGET = 'http://127.0.0.1:8790'
$env:VITE_SAVED_CASES_ENABLED = 'true'
npm run dev -- --host 127.0.0.1 --port 5178 --strictPort
```

已入库的商机和分析会优先从 PostgreSQL 查询。`VITE_USE_MOCK` 保留原前端部分演示功能的配置。默认分析模式无需模型密钥。如果要启用 DeepSeek 结局预测，在仓库根目录的本机 `.env` 配置 `LLM_API_KEY`，再给窗口二的启动命令追加 `--outcome-mode hybrid`。策略仍使用模板。

## 4. 验收

1. 浏览器打开 `http://127.0.0.1:5178/opportunities/case_01/risks?at=75`，确认能看到内置商机的拜访轨迹。
2. 打开 `http://127.0.0.1:5178/cases/new`，输入商机名称以及首条拜访变更。例如字段填 `budget.status`，标签填「预算状态」，新值填「待审批」，证据填「客户表示预算还没批」。
3. 保存后检查统一详情页的五类风险、结局预测和策略对比。点击「新增拜访」再保存一次，使用左侧轨迹切换两次结果。刷新后仍能查到已保存的结果。
4. 如需查 PostgreSQL，在 `sales_agent_dev` 执行 `SELECT case_id, COUNT(*) FROM public.opportunity_events GROUP BY case_id ORDER BY case_id;`。

如果首次启动失败，先检查三个端口是否已占用、数据库密码是否正确，以及数据库初始化是否成功。分析未完成时，商机与拜访保留在数据库，详情页可重试。重启 Agent A 和 Python 后端时，先启动 Agent A，Python 后端再从 PostgreSQL 恢复已保存的新拜访。
