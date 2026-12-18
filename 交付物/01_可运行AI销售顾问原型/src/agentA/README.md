# agentA · 商机风险诊断 Agent

逐帧读取商机变化流，输出五类风险快照（状态 / 等级 / 解释 / 证据 / 缺口），
并通过 HTTP 接口供前端调用。

## 快速开始

```powershell
cd agentA

# 回归测试（30 项）
python -m unittest discover -s tests

# 训练集跑通 + 官方口径评测
python -m src.run_judge --split 01_训练集 --eval

# 前端接口，默认 http://127.0.0.1:8787
python -m app.api_server --port 8787
```

数据集放在仓库根的 `测试数据/北科大_商机风险诊断_学生包_V3_6+2/`（不入库）。
换位置只需设环境变量 `SALE_DATA_ROOT`，路径解析统一在 [sale_paths.py](sale_paths.py)。

## 结构

```text
agentA/
├── sale_paths.py      路径单一事实源（数据集 / 内核 / 产物）
├── src/               读数据 → 记忆 → 判定内核接入 → 校验
│   ├── memory/        loader（features → 帧）、case_memory（分区记忆与检索）
│   ├── agents/        rule_judge_adapter（内核接入、契约与证据校验）
│   ├── common/        官方 schema 校验
│   ├── pipeline.py    端到端管线
│   └── run_judge.py   CLI：跑案例 / 评测 / 生成提交
├── app/api_server.py  前端接口（零第三方依赖，Stdlib Toolkit）
├── kernel/            搭档交付的冻结判定内核（只读依赖，未改判定逻辑）
├── schemas/           商单 / 风险单契约
├── docs/              设计 spec、I/O 规范、接口规范、示例集
├── examples/          样例输入输出
├── tests/             回归测试
├── tools/             数据体检、等级探针、建单工具
└── runs/              训练输出与测试集提交文件
```

## 设计依据

- 设计 Spec：[docs/05_设计Spec.md](docs/05_设计Spec.md)
- I/O 契约：[docs/02_输入输出规范.md](docs/02_输入输出规范.md)
- 前后端接口：[docs/06_前后端接口规范.md](docs/06_前后端接口规范.md)
- 数据库接入：[docs/08_数据库适配.md](docs/08_数据库适配.md)
- 交接说明：[docs/README_agent-a.md](docs/README_agent-a.md)

## 与其它板块的边界

- **上游**：数据集由 `测试数据/` 提供（后续由「数据库」板块接管）。
- **下游**：前端通过 `app/api_server.py` 的 `/api/*` 取数据；Agent B 读取本板块产出的 `RiskSnapshot`。
- **数据层**：`database/` 交付包通过 `POST /api/cases`（新建 `custom_db_` 商机）与 `POST /api/cases/{id}/frames`（追加拜访）驱动本服务，详见数据库接入文档。
- **只读依赖**：`kernel/` 是搭档交付的冻结内核，本次搬移只改了其中的路径常量，判定逻辑与冻结表未动。
