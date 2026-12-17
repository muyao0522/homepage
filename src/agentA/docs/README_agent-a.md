# 商机风险诊断 Agent（v1）

输入商机的逐帧变化流，输出**逐帧的五类风险快照**（状态 / 等级 / 解释 / 证据 / 缺口）。

> 设计依据：[docs/05_设计Spec.md](docs/05_设计Spec.md)｜I/O 契约：[docs/02_输入输出规范.md](docs/02_输入输出规范.md)

## 当前状态：v1 端到端可跑

| 模块 | 状态 |
|---|---|
| 一 读数据 | ✅ 已实现（458 帧 / 656 变化项，三种取值形态保真） |
| 二 记忆 | ✅ 已实现（分区、证据池、实体索引、风险快照版本化） |
| 三/四 判定 | ✅ 已接入搭档的冻结内核 `risk_judge_v1` |
| 五 状态/等级 | 状态已由内核解决；等级为占位（不计分） |
| 六 输出 | ✅ 逐帧快照 + 104 行提交文件 |
| 七 评测 | ✅ 官方口径逐类 P/R/F1 |

## 运行

所有命令在 `agentA/` 目录下执行（模块名 `src` / `app` 以 `agentA` 为包根）：

```bash
cd agentA

# 训练集：跑通 + 评测
python -m src.run_judge --split 01_训练集 --eval

# 测试集：生成提交文件
python -m src.run_judge --split 02_学生测试集 --submission runs/v1/submission.jsonl

# 前端接口（默认 127.0.0.1:8787）
python -m app.api_server --port 8787

# 回归测试
python -m unittest discover -s tests
```

## 实测指标（训练集 6 案例 / 354 帧）

| 类别 | P | R | F1 |
|---|---:|---:|---:|
| budget | 0.812 | 0.650 | 0.722 |
| decision_chain | 1.000 | 1.000 | 1.000 |
| competition | 1.000 | 0.853 | 0.921 |
| timeline | 0.161 | 1.000 | 0.277 |
| relationship | 0.232 | 0.889 | 0.368 |
| **macro-F1** | | | **0.658** |

契约与证据校验：训练 354 帧 + 测试 104 帧，**0 错误**。

## 目录

本 README 位于 `agentA/docs/`，下文路径均相对仓库根的 `agentA/`。

```
sale_paths.py             路径单一事实源（数据集/内核/产物位置都从这里取）
src/
  memory/loader.py        模块一：features → 帧（原始值 + 可读文本）
  memory/case_memory.py   模块二：按案例分区的记忆与检索
  agents/rule_judge_adapter.py  模块三/四接入层（版本核对、契约校验）
  pipeline.py             端到端管线
  run_judge.py            CLI：跑案例 / 评测 / 生成提交
app/api_server.py         HTTP 服务（前端调用，默认 8787）
kernel/                   搭档交付的冻结判定内核（只读依赖）
docs/                     设计 spec、I/O 规范、示例集
schemas/                  商单/风险单契约（deal_sheet / risk_sheet）
tools/                    数据体检与等级探针
runs/v1/                  训练输出与测试集提交文件
```

## 数据准备

数据集单独放在仓库根的 `测试数据/`，不入库：

```
sale_agent/
├── agentA/                               ← 本板块（代码）
├── agentB/
├── 前端/
├── 数据库/                                ← 占位
└── 测试数据/
    └── 北科大_商机风险诊断_学生包_V3_6+2/   ← 自行放置（不入库）
```

`agentA/sale_paths.py` 会依次找：`SALE_DATA_ROOT` 环境变量 → `测试数据/学生包` → 仓库根的学生包（旧布局）。所以换数据位置不用改代码：

```powershell
$env:SALE_DATA_ROOT = "D:\datasets\北科大_商机风险诊断_学生包_V3_6+2"
```

未放置数据时，接口会返回"案例为空"。

## 依赖

- 判分链路：零第三方依赖（Python 3.10+）
- 判定内核：`kernel/risk_judge.py`（冻结版，离线运行，不需要联网/模型）

## 已知限制

1. `level` 是占位（有风险→medium、无风险→low），与金标一致率 20.1%，**不计分、不可用于排序**；
2. `timeline` 假阳 277 帧（P 0.161），是口径决定的，后续再优化；
3. 冻结表只覆盖 8 个已知案例；换新案例会退回在线判定（需模型）；
4. 语料是同一模板的 8 个变体，指标不能直接外推到真实案例。


## 接口文档

前后端接口规范见 [docs/06_前后端接口规范.md](docs/06_前后端接口规范.md)。
