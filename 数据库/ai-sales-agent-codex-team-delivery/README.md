# 学生包 · 商机风险诊断 + 结局预测

运行销售顾问 Agent 完整应用，请从 [团队启动指南](START_HERE.md) 开始。

## 你的任务

对每条商机轨迹的每个 `seq`：

1. 从截至该次拜访的商机变化和 evidence 中找出五类业务风险；
2. 输出 `RiskSnapshot`；
3. 用你的结局模型读取 `RiskSnapshot`，预测最终结局。

```text
features.jsonl
  -> risk model
  -> risk_predictions.jsonl
  -> outcome model
  -> outcome_predictions.csv
```

结局模型**不能**重新读取 features 或 `visits.md`；它只能接收风险诊断结果中的 `context` 和 `risks`。

## 目录

```text
01_训练集/case_01.../
  features.jsonl
  risk_labels.jsonl
  outcome_labels.jsonl
02_学生测试集/case_06, case_08/
  features.jsonl
  submission_template.jsonl
schema/
  feature.schema.json
  risk.schema.json
  outcome.schema.json
starter_baseline.py
evaluate.py
run_pipeline.py
```

## 数据发放边界

| 集合 | 数量 | 学生可见 | 答案 |
|---|---:|---|---|
| 训练 | 6 套：case_01, 02, 03, 04, 05, 09 | features + risk_labels + outcome_labels | 全部给出 |
| 学生测试 | 2 套：case_06, 08 | 仅 features + 两个空模板 | 不给 |
| 冻结验收 | 3 套 | **学生包中完全没有** | 不给 |

所以学生可以充分学习和自测训练集，但只能在 2 套无答案数据上生成提交，最终由老师用冻结集验收。

## 风险输出

每个 `case_id + seq` 一条 JSON：

```json
{
  "case_id": "case_06",
  "seq": 1,
  "context": {"stage": "需求确认", "cadence": {}},
  "risks": {
    "budget": {"status": "present", "level": "medium", "claim": "...", "evidence": [{"seq": 12, "field": "budget.status", "quote": "预算要推迟到下一季度"}], "gaps": ["预算额度", "上会时间"]},
    "decision_chain": {"status": "uncertain", "level": "medium", "claim": "...", "evidence": [], "gaps": []},
    "competition": {"status": "absent", "level": "low", "claim": "暂无", "evidence": [], "gaps": []},
    "timeline": {"status": "absent", "level": "low", "claim": "暂无", "evidence": [], "gaps": []},
    "relationship": {"status": "absent", "level": "low", "claim": "暂无", "evidence": [], "gaps": []}
  }
}
```

## 结局输出

```csv
case_id,seq,pred_outcome,prob_win
case_06,1,丢单,0.08
```

五类结局：

```text
赢单 / 丢单 / 停滞 / 暂停 / 延期
```

## 禁止

- 不要读取 `risk_labels.jsonl` 作为测试特征；
- 不要从 `visits.md` 读取未来信息；
- 不要用版本名猜结局；
- 不要把技术问题当作五类业务风险。

## 提交

```text
学号_姓名_risk_predictions.jsonl
学号_姓名_outcome_predictions.csv
学号_姓名_run_pipeline.py
```

评测会分别计算：

```text
风险单项
结局单项（金标风险输入）
全流程（预测风险输入）
```
