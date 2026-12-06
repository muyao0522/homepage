# 商机风险分类 + 判定（agentA 判定层依赖）

本目录现在是**完整的“分类 + 判定 + 生产接入”实现**：
`risk_router.py` 分类，`risk_agent.py` 判定，`agent_judge.py` 生产接入。
数据、schema、评测脚本、模板等不再放在这里。

## 文件

| 文件 | 用途 |
|---|---|
| `risk_router.py` | 风险分类：L1 字段路由 + 关键词、L3 排除、L4 仲裁，输出候选类别与反证 |
| `risk_agent.py` | 逐类判定库：prompt、DeepSeek 调用、六行解析、状态/确定性/证据校验 |
| `agent_judge.py` | 生产接入：hybrid 候选策略、schema 解析、并发调用、状态结转 |
| `custom_judge.py` | 数据库自建商机的逐帧增量判定 |
| `format.py` | 五类风险公共输出格式：risk_type / level_reason / onset_seq / lifecycle / updated_seq |
| `risk_to_schema.py` | 可选工具：把 agent 文本结果转成 `risk_predictions.jsonl` |
| `test_all_cases.py` | 可选工具：批量跑 case、转换并校验（直接调用上面的库） |
| `.env` | 本地 DeepSeek 配置（含密钥，不提交） |
| `.gitignore` | 忽略 `.env` 等本地文件 |

## 调用关系

```text
agentA/src/risk_core/agent_judge.py
  ├── risk_router.py    # 分类：这一帧可能有哪些风险
  └── risk_agent.py     # 判定：对候选类别逐个分析

agentA/src/risk_core/custom_judge.py
  └── agent_judge.risk_router / agent_judge.ra

agentA/src/judge/*.py
  └── 兼容 shim：只 re-export，旧调用方不变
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
- `agent_judge.py` 已合并进本目录；`src/judge/*.py` 只是兼容 shim。

## 生产策略

默认 `JUDGE_CANDIDATE_MODE=hybrid`：

- `decision_chain`、`budget`、`timeline` 始终判定；
- `competition`、`relationship` 只判路由候选；
- 非候选帧沿用上一次状态；
- `_GUIDE_PATCH` 默认关闭，`JUDGE_CALIBRATE=1` 才启用；
- 每个 seq 的候选类别默认 5 路并发，`JUDGE_CONCURRENCY=1` 可改回串行。

HTTP 服务：

- 内置 8 个案例仍走 `kernel/risk_judge.py`；
- `custom_db_` 新建/追加默认 `JUDGE_MODE=llm`，走 `risk_core/custom_judge.py`（hybrid、逐帧、串行）；
- 没有 `DEEPSEEK_API_KEY` 时自动回退 `blind` 规则判定。


## 五类风险公共格式

输出对齐 `5类风险输出格式/5类风险输出格式/风险输出格式.md`，每条风险包含：

```text
risk_type / status / level / level_reason / onset_seq /
lifecycle / claim / evidence[{seq,field,quote}] / gaps
可选：confidence / updated_seq / extra
```

`format.py` 会补齐：

- `risk_type`：所在类别；
- `onset_seq`：第一次 `status=present` 的 seq；
- `lifecycle`：由 status 与上一帧推导（出现/存续/转变/消除/无）；
- `level_reason`：等级缺失时用 claim 兜底；
- `evidence[].field`：按 seq + 引文反查原始字段，查不到用 `new_facts` 或 `unknown`；
- `updated_seq`：内容变化或首次出现的 seq；
- `status=absent` 强制 `level=low`。

Schema：

```text
agentA/schemas/risk_output.schema.json
agentA/schemas/risk_snapshot.schema.json
```
