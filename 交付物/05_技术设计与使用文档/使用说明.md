# 商机风险诊断与结局策略系统

## 项目简介

输入商机跟进轨迹，系统输出五类风险快照（预算、决策链、竞争、时间进度、客户关系），再由 Agent B 预测最终结局并生成两条可对比策略。前端提供对话输入、商机库、风险/结局/策略/拜访计划页面。

技术栈：Vue 3 + Vite + Pinia + Element Plus；Agent A（Python 标准库 HTTP）、Agent B（FastAPI）、对话编排（FastAPI）、数据服务（Python 标准库 HTTP）；PostgreSQL 18.7；DeepSeek `deepseek-flash`。

## 目录结构

```text
.
├── README.md                # 本文件：环境、依赖、启动、复现、已知限制
├── requirements.txt         # Python 依赖
├── .env.example             # 环境变量模板（只放键名，不放值）
├── src/                     # 业务代码
│   ├── agentA/              # 风险判定（路由 + 逐帧 LLM + 证据/等级/预算门控）
│   ├── agentB/              # 结局与策略（FastAPI）
│   ├── chat_backend/        # 对话编排（抽取、落库、卡片）
│   ├── 数据库/               # 数据服务 + PostgreSQL 存储/重放
│   └── 前端/                 # Vue 3 前端
├── evals/                   # 评测脚本（风险/结局/早期/策略）
├── docs/                    # 技术文档、评测报告、官方口径核对
├── 交付物/                   # 最终交付成果索引（01–07，见 00_交付物清单.md）
├── tests/                   # 端到端辅助脚本
├── 测试数据/                 # 老师原始数据包（只读）
├── runtime/                 # 共享模型配置 runtime/model_config.json（gitignored）
└── runs/                    # 评测输出缓存（gitignored）
```

## 环境与依赖

本机已就绪：

- Python：`C:\Users\Muyao\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`（Agent A 使用）
- Agent B venv：`src/agentB/agentb/.venv`
- 数据服务/对话编排 venv：`src/数据库/.venv`
- 前端：`src/前端/ai-sales-agent-feat-frontend-web/src/frontend/node_modules`
- Node.js：`C:\Program Files\nodejs`
- PostgreSQL：`.pgsql/` 二进制 + `.pgdata/` 数据
- 模型配置：`runtime/model_config.json`（前端“模型设置”页写入，含 Key，已 gitignore）；也可以把 `.env.example` 里的变量设置到进程环境变量

新环境安装 Python 依赖：

```powershell
pip install -r requirements.txt
```

前端依赖安装：

```powershell
cd src\前端\ai-sales-agent-feat-frontend-web\src\frontend
npm install
```

## 一键启动（推荐）

双击根目录的：

```text
启动全部.bat
```

或命令行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_all.ps1
```

脚本按顺序启动 PostgreSQL → Agent A → Agent B → 对话编排 → 数据服务 → 前端，全部隐藏运行，不弹 6 个窗口。

- 主入口：<http://127.0.0.1:5173>
- 日志：`.run\logs\`（每个服务一组 `.out.log` / `.err.log`）
- 进程号：`.run\pids.txt`

## 停止

```text
停止全部.bat
```

或：

```powershell
powershell -ExecutionPolicy Bypass -File .\stop_all.ps1
```

会停止全部服务与 PostgreSQL；数据保留在 `.pgdata`，不会丢失。

## 服务与端口

| 服务 | 端口 | 说明 |
|---|---|---|
| 前端（Vite） | 5173 | 对话 + 商机分析 + 风险/结局/策略/计划 |
| Agent A | 8787 | 风险判定 |
| Agent B | 8000 | 结局预测与策略 |
| 对话编排 | 8788 | 抽取、落库、编排 |
| 数据服务 | 8790 | 商机/拜访/分析/计划 |
| PostgreSQL | 5432 | 数据库 `sales_agent_dev` |

## 复现评测

```powershell
# 1) 全量重跑 Agent A（约 4.5–6 分钟，需要 Key 与余额）
python evals/run_agent_a_all.py --force

# 2) 风险/等级/结局/早期/证据指标
python evals/benchmark.py --dir runs/current --json runs/final_certified.json

# 3) 策略模板评测（秒级，不调用 LLM）
python evals/strategy_metrics.py

# 4) 策略 LLM 改写评测（需要余额）
python evals/strategy_metrics.py --llm
```

当前结果（6 个训练案例 / 354 帧，2026-12-18 过拟合修正后）：

- 风险 macro F1 **0.976**（预算/时间/关系 1.000，决策 0.980，竞争 0.902）
- 等级准确率 **0.695**；结局 End-to-end 准确率 **0.669** / macroF1 **0.645**
- 官方 Outcome-only（老师金标风险输入）准确率 **0.607** / macroF1 **0.564**
- 预算起点延迟 0 帧、早报 0%；证据支撑率 **100%**
- 策略模板通过 6/6；LLM claim 支持 100%，未过校验自动回退模板
- 0.729 是“可区分帧”加总上限（258/354）；当前 End-to-end 命中 237/354。B 的两条案例级手工规则已删除，详见 `docs/AgentB_过拟合修正说明_2026-12-18.md`。

复现细节与指标口径见 `evals/README.md` 与 `docs/`。

## 测试

```powershell
# Agent A（87 项）
cd src\agentA
python -m unittest discover -s tests

# Agent B（18 项）
cd src\agentB\agentb
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

## 数据与官方口径

- 训练集：`测试数据/北科大_商机风险诊断_学生包_V3_6+2/01_训练集`（6 案例、354 帧，含金标）；
- 学生测试集：`02_学生测试集`（2 案例、104 帧，无标签）；
- 冻结集 3 套不在学生包内；
- 老师包的 34 个文件已通过 SHA256 校验，未被改写；推理只读 `features.jsonl`，金标只用于评测。

## 已知限制

- 训练数据仅 6 个案例，冻结集泛化未验证；等级规则在训练集上调过；
- 结局 score 规则依赖等级 severity，因此 Outcome-only 低于 End-to-end；
- 风险竞争类 FP 主要来自“同输入不同标签”的金标噪声；
- LLM 调用有成本/延迟；策略 LLM 路径存在校验回退；
- 当前为本地开发版：无鉴权、CORS 全开、API Key 存本地文件，不可直接暴露公网。

## 文档

- [最终交付成果清单（01–07）](交付物/00_交付物清单.md)
- [项目技术文档（Word）](docs/项目技术文档.docx) / [Markdown](docs/项目技术文档.md)
- [指标优化报告](docs/指标优化报告_2026-12-13.md)
- [官方数据与口径核对](docs/官方数据与口径核对_2026-12-13.md)
- [逻辑正确性测试报告](docs/逻辑正确性测试报告_2026-12-12.md)
- [Agent B 过拟合修正说明](docs/AgentB_过拟合修正说明_2026-12-18.md)
- [评测基座说明](evals/README.md)
