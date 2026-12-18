# 提交说明

## 文件

```text
学号_姓名_risk_predictions.jsonl
学号_姓名_outcome_predictions.csv
学号_姓名_run_pipeline.py
```

## 风险预测

每行：

```json
{"case_id":"case_06","seq":1,"context":{"stage":"需求确认","cadence":{}},"risks":{"budget":{"status":"present","level":"medium","claim":"...","evidence":[],"gaps":[]},"decision_chain":{"status":"uncertain","level":"medium","claim":"...","evidence":[],"gaps":[]},"competition":{"status":"absent","level":"low","claim":"暂无","evidence":[],"gaps":[]},"timeline":{"status":"absent","level":"low","claim":"暂无","evidence":[],"gaps":[]},"relationship":{"status":"absent","level":"low","claim":"暂无","evidence":[],"gaps":[]}}}
```

- `status`: `present / uncertain / absent`
- `level`: `low / medium / high / critical`
- 证据必须引用当前 prefix 里的 `changes[].evidence`。

## 结局预测

```csv
case_id,seq,pred_outcome,prob_win
case_06,1,丢单,0.08
```

- `pred_outcome` 只能是五类之一；
- `prob_win` 0–1。

## 全流程

`run_pipeline.py` 必须完成：

```text
读 features -> 输出 RiskSnapshot -> 用 RiskSnapshot 输出 outcome
```

老师会重新运行该脚本；如果 outcome 脚本绕开 `RiskSnapshot` 直接读 features，全流程成绩无效。
