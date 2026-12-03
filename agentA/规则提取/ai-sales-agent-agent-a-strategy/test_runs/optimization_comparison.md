# 风险 Agent 优化对比记录

- 日期：2026-12-02
- 对比范围：case_05（真实 API，47 个 seq），真值为 `01_训练集/完整版的case/case_05/risk_labels.jsonl`
- 基线产物：`test_runs/case_05/risk_predictions.jsonl`
- 最终版产物：`test_runs_v4/case_05/risk_predictions.jsonl`
- 说明：v2/v3 是中间版本，产物已清理；本文件保留其指标用于对比

## 一、优化目标

针对原分析发现的问题：

1. 合并状态丢失了 `uncertain`，把“不确定”说成“确定”；
2. 信息缺口（未提及/未确认/未排期）被当成风险出现；
3. timeline / relationship 口径过宽，误报严重；
4. `依据` 中的“引文”存在改写、拼接，无法回溯原文。

## 二、版本变化

| 版本 | 主要改动 |
|---|---|
| baseline | 合并生命周期五态；证据只靠自由文本；无 certainty |
| v2 | 增加 `确定性`（present/uncertain/absent）；evidence 逐字校验并在转换时丢弃非原文；初步修正类别口径 |
| v3 | 在 v2 上增加“出现/存续/转变必须有当前 seq 原文”的强约束，并收紧 decision 口径 |
| v4（最终） | 放宽 `存续`（可沿用已确认证据）；恢复 decision_chain 口径；timeline 禁止日期算术推断；budget 保持“信息缺口=uncertain” |

## 三、case_05 指标对比

### 总体

| 指标 | baseline | v2 | v3 | v4 |
|---|---:|---:|---:|---:|
| macro F1 | 0.423 | 0.498 | 0.390 | **0.516** |
| 三分类准确率 | 0.379 | 0.532 | 0.647 | **0.847** |
| present 总数 | 218 | 176 | 91 | 108 |
| uncertain 总数 | 0 | 4 | 79 | 49 |

### 分类别三分类准确率

| 类别 | baseline | v2 | v3 | v4 |
|---|---:|---:|---:|---:|
| budget | 0.000 | 0.043 | 0.979 | **1.000** |
| decision_chain | 0.809 | 0.851 | 0.511 | 0.851 |
| competition | 0.660 | 0.660 | 0.574 | 0.660 |
| timeline | 0.043 | 0.170 | 0.277 | **0.723** |
| relationship | 0.383 | 0.936 | 0.894 | **1.000** |

### 分类别 F1（官方 present 口径）

| 类别 | baseline | v2 | v3 | v4 |
|---|---:|---:|---:|---:|
| budget | 0.000 | 0.000 | 0.000 | 0.000 |
| decision_chain | 0.894 | 0.915 | 0.571 | 0.915 |
| competition | 0.667 | 0.667 | 0.545 | 0.667 |
| timeline | 0.000 | 0.000 | 0.000 | 0.000 |
| relationship | 0.554 | 0.909 | 0.839 | **1.000** |

### 预测状态数量变化

| 类别 | gold present | baseline present | v2 present | v3 present | v4 present |
|---|---:|---:|---:|---:|---:|
| budget | 0 | 47 | 45 | 1 | 0 |
| decision_chain | 38 | 47 | 45 | 15 | 45 |
| competition | 16 | 32 | 32 | 28 | 32 |
| timeline | 0 | 45 | 39 | 34 | 13 |
| relationship | 18 | 47 | 15 | 13 | 18 |

## 四、关键改善

1. **budget 不再误报 present**  
   v4 的 47 个 seq 全部为 `无 + uncertain`，与真值全部为 uncertain 一致；原版全部误报 present。

2. **relationship 达到完美**  
   v4 的 18 个 present 全部命中、29 个 absent 全部正确；原版 47 个全部 present。

3. **timeline 误报显著下降**  
   present 数量从 45 降到 13；新增“不要日期算术推断、只认明确改期/延期/取消”的口径后，三分类准确率从 0.043 升到 0.723。

4. **evidence 可回溯**  
   v4 的 358 条引文中 59 条无法在 features 原文中逐字匹配，转换时全部丢弃；`--strict-evidence` 会在第一条非原文引文处失败。

5. **恢复 uncertain**  
   转换器优先使用 `确定性` 写入 schema status；v4 产出 49 条 uncertain，不再把“不确定”强制压成 present/absent。

## 五、仍然存在的问题

- **timeline 仍有 13 条 present 误报**：依据是“会议多次取消”“试运行无人跟进”，真值把 timeline 全部标为 absent，属于类别边界分歧；
- **competition precision 仍为 0.50**：16 条真 present、16 条误报，且首次出现普遍偏早；
- **官方 F1 对 uncertain 不友好**：`evaluate.py` 只把 `present` 当正例，budget 即使正确判成 uncertain，F1 仍为 0；
- **仅重跑了 case_05**：其他 5 个训练 case 尚未用 v4 跑，不能据此判断全量泛化。

## 六、“刻舟求剑”审计

### 1. 运行时没有 gold 泄漏

- `risk_agent.py` 只读取 `features.jsonl`；代码中无 `risk_labels` / `outcome_labels` / `onset_seq` / `final_outcome` 关键字；
- 实际运行头部显示数据文件为 `01_训练集/case_05/features.jsonl`；
- `features.jsonl` 不含 `risks` 等标签字段；
- 未发现引用未来 seq 的依据。

### 2. 存在“自我答案回灌”

prompt 中带有此前每个 seq 的 agent 输出和上一状态，模型会复用旧判断：

| 类别 | present 区块 | 依据无当前 seq 引用 | 依据与上一 seq 完全相同 |
|---|---:|---:|---:|
| decision_chain | 47 | 14（29.8%） | 12 |
| competition | 32 | 27（84.4%） | 27 |
| timeline | 13 | 9（69.2%） | 8 |
| relationship | 18 | 11（61.1%） | 10 |

典型例子：

- timeline seq 33/38 的依据与 seq 32 完全相同；
- competition 有 27 个区块直接复制 seq 16 的竞品证据；
- relationship seq 31 的依据与 seq 30 完全相同。

### 3. 调参与评测同源

v4 的 prompt 规则是看了 case_05 的 gold 错误后调整的，随后又在 case_05 上做 A/B，属于 **in-sample 调参**。因此：

- 上表中的提升不能证明泛化；
- 应冻结 v4 prompt，在未参与调参的 case_01–04、09 上重跑，或做 case 级交叉验证。

## 七、复现方式

```bash
# 用 v4 重跑 case_05（真实 API）
python3 test_all_cases.py --only case_05 --workdir test_runs_v4

# 旧版产物
test_runs/case_05/risk_predictions.jsonl

# 查看引文校验与状态统计
cat test_runs_v4/case_05/convert.log
```

## 八、说明

- 本文件仅用于工作留痕，未提交 Git；
- 指标由 `evaluate.py` 同款 present 口径和逐条三分类对比计算；
- 训练集真值本身带主观性，timeline / relationship 的边界尤其明显。
