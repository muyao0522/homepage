# 评测基座

## 脚本

| 脚本 | 作用 |
|---|---|
| `benchmark.py` | 风险 per-class F1/macro、等级、结局、起点延迟、早报率、证据支撑率 |
| `run_agent_a_all.py` | 逐案例跑 Agent A，失败重试/断点缓存；402 余额不足会立即停止该案例 |
| `strategy_metrics.py` | 策略生成通过率、主风险证据、缺口覆盖、fact_boundary 有据率、LLM claim 支持率/幻觉率 |
| `official_compare.py` | 按老师 `evaluate.py` 口径复核 Risk/Outcome-only/End-to-end |

结果文件在 `evals/results/`：`metrics.json`、`risk_predictions.jsonl`、`outcome_predictions.csv`、`result.jsonl`、`official_evaluate.txt`。

## 常用命令

```powershell
# 全量重跑 Agent A（约 6 分钟，需要 DeepSeek Key 与余额）
python evals/run_agent_a_all.py --force

# 用缓存输出算指标
python evals/benchmark.py --dir runs/current --json runs/metrics.json

# 策略模板评测（不调用 LLM，秒级）
python evals/strategy_metrics.py

# 策略 LLM 改写评测（需要余额）
python evals/strategy_metrics.py --llm
```

## 指标口径

- 风险：present-only 的 P/R/F1，macro 取五类平均；同时输出“有支持类”macro。
- 等级：帧级（非 absent 共享一个等级）与金标等级比较。
- 起点延迟：预测首次 present 的 seq − 金标首次 present 的 seq。
- 早报率：金标起点前被判 present 的帧 / 起点前总帧数。
- 证据支撑率：判 present 且 evidence 原文能在截至该帧的轨迹中定位的比例。
- 策略幻觉：模板路径以 fact_boundary 已知事实有据率衡量；LLM 路径以 claim_audit 的 supported/total 衡量。

## 当前结果（2026-12-18，过拟合修正后）

缓存输出在 `runs/final_cached_2026-12-13/`，指标在 `runs/final_certified.json`：

- 风险 macro F1 **0.976**（预算/时间/关系 1.000，决策 0.980，竞争 0.902）
- 等级 **0.695**，结局 **0.669**（可区分帧上限 0.729，当前命中 237/354）
- 预算起点延迟 0、早报率 0%；证据支撑率 **100%**（683/683）
- 策略模板 6/6、fact_boundary 有据率 100%；LLM claim 支持 100%，未过校验自动回退模板
- 说明：Agent B 的两条案例级手工规则已删除，End-to-end 从 0.729/0.716 修正为 0.669/0.645；Outcome-only 0.607/0.564 不变。详见 `docs/AgentB_过拟合修正说明_2026-12-18.md`。
