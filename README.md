# 商机顾问系统

## 一键启动（推荐）

双击：

```text
启动全部.bat
```

或命令行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_all.ps1
```

脚本会依次启动 PostgreSQL、Agent A（风险）、Agent B（结局/策略）、对话编排、数据服务、前端，并等待端口就绪，全部以**隐藏进程**运行，不弹 6 个窗口。

- 主入口：http://127.0.0.1:5173
- 日志目录：`.run\logs\`（每个服务一组 `.out.log` / `.err.log`）
- 进程号：`.run\pids.txt`

## 一键停止

```text
停止全部.bat
```

或：

```powershell
powershell -ExecutionPolicy Bypass -File .\stop_all.ps1
```

会结束所有已启动的服务和 PostgreSQL；数据保留在 `.pgdata`，不会丢失。

## 服务与端口

| 服务 | 端口 | 说明 |
|---|---|---|
| 前端（Vite） | 5173 | 对话 + 商机分析 + 风险/结局/策略/计划 |
| Agent A | 8787 | 风险判定 |
| Agent B | 8000 | 结局预测与策略 |
| 对话编排 | 8788 | 抽取、落库、编排 |
| 数据服务 | 8790 | 商机/拜访/分析/计划 |
| PostgreSQL | 5432 | 数据库 `sales_agent_dev` |

## 前置依赖（本机已就绪）

- `.pgsql/` 与 `.pgdata/`（本地 PostgreSQL 与数据）；
- `agentB/agentb/.venv`；
- `数据库/.venv`（同时供对话编排使用）；
- `前端/ai-sales-agent-feat-frontend-web/src/frontend/node_modules`；
- Node.js：`C:\Program Files\nodejs`；
- Agent A 解释器：`C:\Users\Muyao\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`（不存在时回退 `python`）；
- 模型配置：`runtime/model_config.json`（含 Key，已 gitignore，不入库）。

## 注意

- 新商机分析会真实调用 DeepSeek，按 token 计费；
- 端口已被占用时会跳过对应服务；停止脚本会按端口清理残留；
- 若上次进程被强杀，`start_all.ps1` 会自动清理已失效的 `.pgdata/postmaster.pid`；
- 启动失败时先看 `.run\logs\<服务名>.err.log`。
