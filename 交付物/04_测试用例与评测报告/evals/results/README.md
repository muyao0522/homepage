# 评测结果（6 个训练案例 / 354 帧）

数据来源：2026-12-13 统一重跑（当前代码）。

| 文件 | 说明 |
|---|---|
| `metrics.json` | 风险/等级/结局/早期/证据汇总 |
| `risk_predictions.jsonl` | 354 条 RiskSnapshot 预测（官方 risk schema 兼容） |
| `outcome_predictions.csv` | 354 条结局预测（case_id, seq, pred_outcome, prob_win） |
| `result.jsonl` | 风险 + 结局合并结果（便于查看） |
| `official_evaluate.txt` | 老师 `evaluate.py` 与本仓库复核脚本的输出 |

## 关键数字

- 风险 macro F1：**0.976**（预算 1.000 / 决策链 0.980 / 竞争 0.902 / 时间 1.000 / 关系 1.000）
- 等级帧级准确率：**0.695**
- 结局（End-to-end，预测风险输入）：acc **0.729**，macroF1 **0.716**
- 结局（Outcome-only，老师金标风险输入）：acc **0.607**，macroF1 **0.564**
- 预算起点延迟 0 帧、早报 0%；证据支撑率 **100%**
- 策略模板 6/6；用户可见幻觉率 0%

## 复现

```powershell
python evals/benchmark.py --dir runs/current --json runs/final_certified.json
python evals/strategy_metrics.py
python evals/official_compare.py
```
