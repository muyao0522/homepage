# case 端到端测试

用官方训练集的真实数据，把「Agent A → Agent B → 数据层报告 → PostgreSQL」和「对话窗口 → 编排后端 → A/B」两条链路各跑一遍。

## 文件

| 文件 | 层级 | 用途 |
| --- | --- | --- |
| `case_e2e.py` | 库级 | 单案例 6 阶段：数据契约 / A 快照 / B 结局 / 数据层报告 / PG 落库回读 / 冻结基线 |
| `chat_replay.js` | UI 级 | 在真实对话窗口逐条发送某个案例的拜访，留存截图与 trace |
| `chat_replay_vs_gold.py` | 对照 | 把对话回放结果与 `risk_labels` / `outcome_labels` 逐帧比对 |
| `baseline_<case>.json` | 基线 | 首次运行自动生成，之后逐项比对，用于捕捉回归 |

## 运行

```powershell
# 前置
.\数据库\start_pg.ps1                 # PostgreSQL
$env:PGPASSWORD = "postgres"

# 库级（需要 Agent A 8787 + Agent B 8000；--offline 则只需 PostgreSQL）
数据库\.venv\Scripts\python.exe tests\e2e\case_e2e.py --case case_09
数据库\.venv\Scripts\python.exe tests\e2e\case_e2e.py --case case_09 --offline

# 对话回放（需要 5173 前端在聊天后端模式、8788 对话后端、A/B）
node tests\e2e\chat_replay.js case_09            # 回放
node tests\e2e\chat_replay.js case_09 --clean    # 回放前先清空旧的对话测试数据
python tests\e2e\chat_replay_vs_gold.py --case case_09

# 单独清理：SQLite 全部会话 + PostgreSQL 的 custom_db_ 商机
数据库\.venv\Scripts\python.exe tests\e2e\clean_chat_data.py
```

> **每回放一次就会新建 1 个会话 + 1 个商机**。跑多轮后前端会堆一大堆对话，
> 用 `--clean` 或 `clean_chat_data.py` 清理；清理后数据库回到 8 个内置案例。

退出码：库级脚本 `0` 通过 / `1` 失败（失败也写 `runs/e2e/<case>/result.json`）。

## 选哪个案例

6 个训练案例里，**case_09 的测试价值最高**：

| 案例 | 结局 | 阳性风险类别 | 说明 |
| --- | --- | --- | --- |
| case_01 | 赢单 | 2 类 | 结局是常量，评估不了结局 |
| case_02 | 延期 | 3 类 | |
| case_03 | 丢单 | 2 类 | |
| case_04 | 暂停 | 2 类 | |
| case_05 | 停滞 | 3 类（含关系） | |
| **case_09** | **丢单** | **4 类（含预算/时间）** | 覆盖最广、起点分散 |

## 当前结果

| 指标 | case_01（库级） | case_09（库级） | case_09（对话级） |
| --- | ---: | ---: | ---: |
| 风险 macro-F1（五类） | 0.400 | 0.652 | 0.360 |
| 决策链 F1 | 1.000 | 1.000 | 1.000 |
| 竞争 F1 | 1.000 | 0.800 | 0.800 |
| 时间进度 F1 | 0.000（无阳性） | 1.000 | 0.000（53 帧全漏） |
| 预算 F1 | 0.000（无阳性） | 0.462（R 0.30） | 0.000（30 帧全漏） |
| 客户关系 | 无阳性 | **0.000（53 帧假阳）** | 结构性不可检出 |
| 结局 vs 金标 | 31/75 | **0/57** | **0/57** |

结论与根因见 [runs/e2e/case_09/analysis.md](../../runs/e2e/case_09/analysis.md)。

## 基线怎么维护

- 首次运行 `case_e2e.py --case <id>` 会生成 `baseline_<id>.json`；
- 之后每次运行都要求 tp/fp/fn、等级命中、证据条数、结局命中逐项一致；
- **有意修改**内核/打分器/词表后：删掉对应基线重跑，review 新指标再提交；
- 无意差异会直接 FAIL 并打印 expected / actual。

> **数据库策略（C 方案）**：全链测试直接写开发库 `sales_agent_dev`，每次运行带一个版本号
> （`e2e_YYYYMMDDTHHMMSS`），**只追加、不删除**。同一案例的多次运行以 `judge_version` 区分；
> `risk_snapshots` 已加该列（`数据库/migrations/001_judge_version.sql`）。
> 用 `python tests/e2e/check_db_sync.py` 查看每个案例各版本的行数。
>
> 旧库 `sales_agent_test` 是早期方案留下的，已不再使用。
>
> 注意：历史接口默认返回「最新版本」，所以跑完测试后，数据库前端看到的这两个案例会是最新测试版本。
