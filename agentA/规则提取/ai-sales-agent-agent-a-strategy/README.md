# 商机风险判定 Agent（agentA 判定层依赖）

本目录只保留 `agentA/src/judge/agent_judge.py` 实际使用的代码和两个独立工具。
原始学生包中的数据、schema、评测脚本、模板等**已移到备份目录**，不再在这里维护。

## 保留文件

| 文件 | 用途 |
|---|---|
| `risk_agent.py` | 判定层核心：被 `agentA/src/judge/agent_judge.py` 直接 `import risk_agent` |
| `risk_to_schema.py` | 可选工具：把 agent 文本结果转成 `risk_predictions.jsonl` |
| `test_all_cases.py` | 可选工具：批量跑 case、转换并校验 |
| `.env` | 本地 DeepSeek 配置（含密钥，不提交） |
| `.gitignore` | 忽略 `.env` 等本地文件 |

## 已移走的重复 / 未使用内容

备份目录：

```text
agentA/规则提取/_backup_20261205/ai-sales-agent-agent-a-strategy/
```

包含：

- `01_训练集/`、`02_学生测试集/`、`test_runs/`
- `schema/`、`evaluate.py`、`starter_baseline.py`、`manifest.json`、`SHA256SUMS.txt`
- `README.md`、`风险速查表.md`、`风险速查表.docx`、`submission_说明.md`
- `outcome_agent.py`、`strategy_agent.py`、`run_pipeline.py`、`run_ablation.py`、`ablation_report.json`
- `.env.example`

这些文件在以下位置有正式副本，后续请直接使用外部副本：

- 数据、schema、评测脚本、模板、速查表：
  `../../../测试数据/北科大_商机风险诊断_学生包_V3_6+2/`
- 交付包版本（evaluate、模板、数据库等）：
  `../../../数据库/ai-sales-agent-codex-team-delivery/`
- `.env.example`：
  `../../../数据库/ai-sales-agent-codex-team-delivery/.env.example`

确认不再需要后，可以直接删除备份目录。

## 运行方式

判定层不需要从这里启动，正常入口是：

```bash
cd agentA
python -m src.run_judge_agent --case <数据根>/01_训练集/case_09 --dry-run
```

独立工具（在仓库根目录执行）：

```bash
cd agentA/规则提取/ai-sales-agent-agent-a-strategy

# 空跑一个 case
python risk_agent.py case_05 --dry-run

# 批量测试（默认数据根已指向 测试数据/.../01_训练集）
python test_all_cases.py --mock
python test_all_cases.py --only case_05 --workdir ../../../test_runs_v5

# 文本转 schema
python risk_to_schema.py out.txt <数据根>/01_训练集/case_05 -o risk_predictions.jsonl
```

`risk_agent.py` 的 `case_id` 查找会自动回退到：

```text
<repo>/测试数据/北科大_商机风险诊断_学生包_V3_6+2/{01_训练集,02_学生测试集}/<case_id>/features.jsonl
```

## 说明

- 本目录不再保存数据副本，避免与 `测试数据/`、`数据库/` 中的正式文件重复；
- 判定口径、prompt、状态机仍全部在 `risk_agent.py`；
- `agent_judge.py` 里的 `_GUIDE_PATCH`、候选过滤、`carry_forward` 属于集成层新增逻辑，不在本目录。
