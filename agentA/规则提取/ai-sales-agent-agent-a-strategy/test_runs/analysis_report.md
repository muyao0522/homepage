# 商机风险 Agent 效果对比分析

- 分析时间：2026-12-01 20:46
- Agent 输出：`test_runs/case_*/risk_predictions.jsonl`（真实 API 运行，6 个 case，354 个 seq，1770 条风险）
- 真值：`01_训练集/完整版的case/case_*/risk_labels.jsonl`
- 评测口径：与 `evaluate.py` 一致，只把真值 `status == "present"` 视为正例

## 一、核心结论

当前 agent 属于**高召回、低精确**的过度报警型模型：

- 真值中的 628 条 `present` 全部命中，**召回率 100%**；
- 但预测出的 1646 条 `present` 中只有 628 条为真，**精确率 38.2%**；
- 官方 macro F1 = **0.489**，仅略高于“所有风险永远判 present”的基线 0.456；
- 真值 `uncertain` 一条都未被预测出来。

## 二、总体指标

| 指标 | 数值 |
|---|---:|
| 真值 present / uncertain / absent | 628 / 348 / 794 |
| 预测 present / uncertain / absent | 1646 / 0 / 124 |
| Precision / Recall | 38.2% / 100% |
| TP / FP / FN | 628 / 1018 / 0 |
| 三分类准确率 | 41.2% |
| 官方 macro F1 | 0.489 |
| “全判 present”基线 macro F1 | 0.456 |

三分类混淆矩阵（行=预测，列=真值）：

| 预测 \ 真值 | present | uncertain | absent |
|---|---:|---:|---:|
| present | 628 | 326 | 692 |
| uncertain | 0 | 0 | 0 |
| absent | 0 | 22 | 102 |

## 三、分类别表现

| 类别 | 真值 P/U/A | 预测 present | P | R | F1 | 全 present 基线 F1 |
|---|---|---:|---:|---:|---:|---:|
| budget | 60 / 294 / 0 | 332 | 0.181 | 1.000 | 0.306 | 0.290 |
| decision_chain | 300 / 54 / 0 | 354 | 0.847 | 1.000 | 0.917 | 0.917 |
| competition | 197 / 0 / 157 | 264 | 0.746 | 1.000 | 0.855 | 0.715 |
| timeline | 53 / 0 / 301 | 342 | 0.155 | 1.000 | 0.268 | 0.260 |
| relationship | 18 / 0 / 336 | 354 | 0.051 | 1.000 | 0.097 | 0.097 |

要点：

- **decision_chain**：方向基本正确，首次出现 seq 6/6 与真值一致；但真值 85% 为 present，F1 与“全判 present”相同，54 条 uncertain 被升级为 present。
- **competition**：唯一明显超过基线的类别（+0.14），能判出 90 条真 absent，但仍有 67 条误报，且首次出现普遍偏早。
- **budget**：能识别“预算有问题”的存在性（present+uncertain 口径下 P=1.000、R=0.938），但把 272 条真 uncertain 断言成 present；官方 F1 只有 0.306。
- **timeline**：真 absent 上误报率 96%，基本失效。
- **relationship**：354 条全部判 present，真 absent 336 条全部误报，基本失效。

注：case_09 的 timeline F1=0.98 仅因该 case 真值 53/57 为 present；case_01/02/03/04 的 timeline、relationship 真值无 present，故 F1=0。

## 四、生命周期状态问题

Agent 原始状态统计（1770 个区块）：

| 类别 | 出现 | 存续 | 转变 | 消除 | 无 |
|---|---:|---:|---:|---:|---:|
| budget | 6 | 304 | 22 | 1 | 21 |
| decision_chain | 6 | 298 | 50 | 0 | 0 |
| competition | 6 | 234 | 24 | 0 | 90 |
| timeline | 6 | 284 | 52 | 0 | 12 |
| relationship | 6 | 298 | 50 | 0 | 0 |

- 每类恰好 6 次“出现”，即每个 case 一次；
- 之后基本停在“存续”，全部数据仅出现 1 次“消除”；
- 典型区间：case_01 competition 预测 (16→75)、真值 (32→75)；timeline 预测 (3→75)、真值无；relationship 预测 (1→75)、真值无；
- 状态转移本身合法（agent 日志 0 条转移告警），问题在语义：把“没有新证据”当成“风险继续存续”。

## 五、证据引用质量

- 预测 evidence 共 7000 条，能在 features 中精确匹配原文 5700 条，占 **81.4%**；
- 真值 evidence 726 条全部可匹配（100%）；
- 分类支持率：timeline 99.1%、relationship 84.0%、competition 81.2%、budget 79.7%、decision_chain 72.5%；
- 说明约 18.6% 的“引文”是模型自行拼接/概括，不完全可审计。

## 六、当前可用性与改进建议

可用性：

- 适合作为“先全部捞出来再人工筛”的高召回预警；
- decision_chain、competition 可参考，但需人工复核；
- timeline、relationship 误报率过高，暂不建议直接使用；
- budget 的告警应理解为“预算存在不确定性”，不是“风险已确认”。

改进优先级：

1. 恢复 `uncertain` 或单独的置信度，避免把“不确定”说成“确定”；
2. prompt 明确：“未提及/未确认/未排期”不算风险出现，`出现/存续` 必须有当前 seq 的具体不利事实；
3. `存续` 必须引用本 seq 新证据，连续无新证据时允许转 `消除/无`；
4. 修正 timeline / relationship 的类别边界；
5. evidence 强制原文引用，后处理校验 `quote in features`。

## 七、说明

- 本报告仅基于 6 个训练 case，真值标注本身带主观性，结论用于工作留痕；
- 报告文件未提交 Git。

## 八、优化后 A/B（case_05）

在原分析基础上做了 4 项优化：恢复 `确定性`（present/uncertain/absent）、收紧“出现/存续”的当前事实要求、修正 timeline/relationship 口径、evidence 逐字校验。

只重跑了 case_05（真实 API，47 个 seq）：

| 指标 | 优化前 | 优化后 |
|---|---:|---:|
| macro F1 | 0.423 | **0.516** |
| 三分类准确率 | 0.379 | **0.847** |
| budget 三分类准确率 | 0.000 | **1.000** |
| decision_chain 三分类准确率 | 0.809 | 0.851 |
| competition 三分类准确率 | 0.660 | 0.660 |
| timeline 三分类准确率 | 0.043 | **0.723** |
| relationship 三分类准确率 | 0.383 | **1.000** |

关键变化：

- budget：47 条全部输出 `uncertain`，不再误报 `present`；
- relationship：18 条 present 全部命中，29 条 absent 全部正确；
- timeline：误报从 45 条降到 13 条；
- evidence：358 条中 59 条非原文被丢弃，输出 JSONL 内不再含无法核验的引文；`--strict-evidence` 会在第一条非原文引文处失败；
- agent 日志中 59 条引文告警均为“引文无法在 features 中找到”，无状态转移/确定性组合错误。

仍存在的问题：

- timeline 剩余 13 条 present 的关键依据是“会议多次取消”“试运行无人跟进”等事实，真值把 timeline 全部标为 absent，属于类别边界分歧；
- competition 的 precision 仍为 0.50，误报 16 条；
- 本次只验证了 case_05，其余 case 尚未用新版本重跑。

相关产物：`test_runs_v4/case_05/agent_output.txt`、`risk_predictions.jsonl`、`convert.log`。
