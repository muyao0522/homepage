# 风险判定板块 v1（已冻结）

> 版本：`risk_judge_v1`　冻结日期：2026-11-25　口径指纹：`dc6b709c13d2…eb1a57b`
> 主线代码：`规则提取/risk_judge.py`　冻结核对：`rules_eval/FROZEN_v1.json`
> 本文档是模块 3 / 4 接入时的唯一依据。

---

## 1. 它是什么

输入一个商机的 `features.jsonl`（逐帧变化流），输出**逐帧的 RiskSnapshot**（官方 schema）：

```
五类风险 × 每帧 = 2,290 个判定单元（8 个 case / 458 帧）
每类给出：status / level / claim / evidence / gaps
```

判定方式不是"逐帧分类"，而是**先定 onset（风险从第几帧成立），再向后锁存**——这与金标的阶跃形态一致，也让风险不会"今天有明天没有"。

## 2. 对外接口

```python
import sys; sys.path.insert(0, "规则提取")
from risk_judge import judge_file, judge_snapshots, validate_snapshots, CATEGORIES, FROZEN_PATH

snaps = judge_file("北科大_商机风险诊断_学生包_V3_6+2/01_训练集/case_01")   # 离线，用冻结表
snaps = judge_file(".../case_03", live=True, cfg=("sk-...", "https://api.deepseek.com", "deepseek-chat"))
errs  = validate_snapshots(snaps, rows)        # V1–V10 可校验部分
```

- **默认离线**：读 `rules_eval/onsets_frozen.json`，不联网、结果确定、可重复。
- **新 case**：冻结表里没有 → 自动退回在线 LLM 判定（3 轮多数决）。
- 模块 3 / 4 建议只用 `judge_file()` / `judge_snapshots()`，不要自己拼 prompt。

命令行：

```bash
python 规则提取/risk_judge.py --input .../case_01 --out out.jsonl --validate --eval
```

## 3. 输出契约与填充策略

| 字段 | 我们的行为 | 是否可信 |
|---|---|---|
| `status` | present（onset 起）/ absent | ✅ 主指标，实测 macro F1 0.657 |
| `evidence` | 由程序从 `changes[].evidence` **逐字回填**该 onset 那一帧的原句 | ✅ 100% 可回溯（V4 全过） |
| `claim` | `seq{onset} 起该项风险成立：{原句前 40 字}` | ⚠️ 模板句，不是生成的解释 |
| `level` | present→`medium`，absent→`low`（快照级） | ❌ **占位实现**，无等级模型；评测不读，业务需另定 |
| `gaps` | 文档 §2.8 模板（固定文案） | ⚠️ 模板，不是按 case 生成 |
| `context` | 原样透传 `stage_after` / `cadence` | ✅ |

**给模块 3 / 4 的提醒**：如果下游要用 `level` 或 `claim` 做决策，目前这两个字段是占位实现，请先不要依赖。

## 4. 实测指标

训练集 6 个 case / 354 帧，官方 `evaluate.py` 复核一致：

| 类别 | P | R | F1 |
|---|---:|---:|---:|
| budget | 0.812 | 0.650 | 0.722 |
| decision_chain | 1.000 | 1.000 | **1.000** |
| competition | 1.000 | 0.853 | **0.921** |
| timeline | 0.161 | 1.000 | 0.277 |
| relationship | 0.232 | 0.889 | 0.368 |
| **macro** | — | — | **0.657** |

识别时机：**16 个金标 onset 全部检出（漏检 0）**，其中 11 个精确命中同一帧、1 个提前、4 个延迟；额外误报 onset 6 个。

## 5. 已锁定的口径（来自数据实测，见 `rules_eval/口径表.md`）

| 类别 | 口径 |
|---|---|
| 预算 | 只有**明确不利事实**（跨年重新立项 / 冻结 / 预算口径收紧）才算成立；「给出报价区间」「确认审批层级」不算 |
| 决策链 | 业务负责人表态支持但**无拍板证据** → 成立 |
| 竞争 | 只有**正式对比竞品方案**算事实；「了解竞品介入情况」属待办 |
| 时间进度 | 客户给出**优先级 / 先后顺序** → 成立 |
| 客户关系 | 客户态度、关键人角色发生变化 → 成立 |

证据政策：**信号可以来自 `new_facts`，但 quote 必须逐字来自 `changes[].evidence`**。

## 6. 已知限制（模块 3/4 必须知道）

1. **时间进度最弱**（F1 0.277）：同一句话在 6 个 case 里只有 1 个被判为风险，采纳该口径必然带来 277 帧假阳。
2. **预算时序对不齐**：事实线索出现在第 13/19/49 帧，金标起点在第 28 帧，两者矛盾，只能取其一。
3. **竞争有 2 个 case 会晚 13–16 帧**：它们的 onset 落在"了解竞品介入"那一帧，与口径冲突。
4. **`level` / `gaps` / `claim` 是占位**，不要用于下游决策。
5. 冻结表只覆盖 8 个已知 case；新 case 会走在线判定，结果可能不同（模型调用）。
6. 这套语料是同一模板生成的 8 个变体（93% 帧逐字重复），**换到真实案例时行为未知**。

## 7. 改这块的规矩

任何改动都会让 `spec_fingerprint` 变化，`risk_judge` 会在加载冻结表时打印告警。流程：

1. 改 `risk_llm_judge.py` 里的 `SYSTEM`（唯一的 prompt 事实源）或 `risk_judge.py` 的 `GAPS` / `LEVEL_*`；
2. `SPEC_VERSION` 升版（`risk_judge_v2`）；
3. `python 规则提取/risk_judge.py --freeze --samples 3 --env-file <key> ` 重跑冻结；
4. 更新 `rules_eval/FROZEN_v1.json` 的指纹与指标；
5. 通知模块 3 / 4 重新回归。

## 8. 文件清单

**主线（模块 3/4 可依赖）**

| 文件 | 作用 |
|---|---|
| `risk_judge.py` | 判定板块本体：接口 + 物化 + 校验 |
| `risk_llm_judge.py` | prompt / 口径的事实源 + 在线判定实现（`SYSTEM` 在此） |
| `rules_eval/onsets_frozen.json` | 8 个 case 的冻结 onset（离线数据源） |
| `rules_eval/FROZEN_v1.json` | 冻结核对：指纹、指标、口径、限制、变更协议 |
| `rules_eval/risk_predictions_frozen_v1.jsonl` | 458 帧的完整预测（训练集+测试集） |
| `rules_eval/口径表.md` | 每条口径的数据依据与得分影响 |

**过程产物（保留存档，不作为主线）**：`risk_agent.py`（搭档原版）、`risk_rules.from_prompt.json/.md`、`eval_from_prompt_rules.py`、`risk_detector.py`（拟合版 0.895）、`risk_detector_blind.py`（盲测 0.417）、`audit_budget.py`、`rules_eval/report.md`、`detector_report.md`、`blind_report.md`、`llm_judge_report.md`。
