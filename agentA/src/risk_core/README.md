# 商机风险分类 + 判定（agentA 判定层依赖）

本目录现在是**完整的“先判断风险类别，再分析具体内容”实现**：
`risk_router.py` 负责分类，`risk_agent.py` 负责逐类判定。
数据、schema、评测脚本、模板等不再放在这里。

## 文件

| 文件 | 用途 |
|---|---|
| `risk_router.py` | 风险分类：L1 字段路由 + 关键词、L3 排除、L4 仲裁，输出候选类别与反证 |
| `risk_agent.py` | 逐类判定库：prompt、DeepSeek 调用、六行解析、状态/确定性/证据校验 |
| `risk_to_schema.py` | 可选工具：把 agent 文本结果转成 `risk_predictions.jsonl` |
| `test_all_cases.py` | 可选工具：批量跑 case、转换并校验（直接调用上面的库） |
| `.env` | 本地 DeepSeek 配置（含密钥，不提交） |
| `.gitignore` | 忽略 `.env` 等本地文件 |

## 调用关系

```text
agentA/src/judge/agent_judge.py
  ├── from src.risk_core import risk_router   # 分类：这一帧可能有哪些风险
  └── from src.risk_core import risk_agent    # 判定：对候选类别逐个分析

agentA/src/judge/custom_judge.py
  └── aj.risk_router.route_change / aj.ra.*
```

## 运行

正常入口（判定层，不需要直接运行本目录）：

```bash
cd agentA
python -m src.run_judge_agent --case <数据根>/01_训练集/case_09 --dry-run
```

分类回归测试：

```bash
cd agentA
python tests/test_classify.py
```

独立工具：

```bash
cd agentA/src/risk_core

# 批量 mock 测试（默认数据根：测试数据/.../01_训练集）
python3 test_all_cases.py --mock

# 文本转 schema
python3 risk_to_schema.py out.txt <数据根>/01_训练集/case_05 -o risk_predictions.jsonl
```

## 说明

- 本目录不保存数据副本，统一使用 `测试数据/`、`数据库/` 下的正式文件；
- `risk_agent.py` 已移除未使用的 CLI、多线程 `RiskWorker`、动态 `RowSource` 和文本落盘逻辑；
- 分类规则全部在 `risk_router.py`，判定口径、prompt、状态机在 `risk_agent.py`；
- `agent_judge.py` 里的 `_GUIDE_PATCH`、候选过滤、`carry_forward` 属于集成层逻辑。
