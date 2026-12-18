# 01 可运行 AI 销售顾问原型

## 启动

```text
双击根目录：启动全部.bat
```

或命令行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_all.ps1
```

启动窗口会显示 **http://127.0.0.1:5173**，并等待用户按键后再关闭，不会直接消失。

需要先满足：`.pgsql/.pgdata`、`src/agentB/agentb/.venv`、`src/数据库/.venv`、前端 `node_modules`、`runtime/model_config.json`（模型 Key）已就绪。若使用自己的环境，按 `交付物/02_完整源代码与启动说明/README.md` 安装。

## 已覆盖的功能

| 要求 | 页面/入口 | 说明 |
|---|---|---|
| 案例选择 | `/opportunities` 商机列表 | 选择已保存商机，进入风险/证据/结局/策略页面 |
| 输入 | `/chat` 对话页 | 自然语言新建商机或追加拜访；也支持上传 features JSON/JSONL（前 20 帧） |
| 风险诊断 | `/opportunities/:caseId/risks` | 五类风险、状态、等级、缺口、起止帧 |
| 证据呈现 | `/opportunities/:caseId/evidence` | 风险证据回指原文，含 `seq` 和 field |
| 双策略比较 | `/opportunities/:caseId/strategy` | 策略 A/B、收益、代价、新风险、下一步拜访 |
| 情境变化复测 | `/opportunities/:caseId/scenario` | 调用 Agent B what-if，比较变化前后的结局/风险 |
| 结果展示 | 结局页、商机详情、计划页 | 结局、赢单概率、趋势、拜访计划 |

## 验收用对话输入

按顺序发送以下 4 条消息（1 条创建 + 3 条追加拜访）：

```text
新建商机：客户华星科技，商机名称研发数据平台。预算约80万，还没批，需要分管副总裁审批；竞品A在接触；希望12月上线；关键人叶知秋目前支持。
```

```text
追加拜访：预算被削减到60万，评审会已排期下周三；竞品A已经退出。
```

```text
追加拜访：关键人叶知秋调岗，不再负责这个项目；上线时间推迟到明年1月。
```

```text
追加拜访：采购流程暂停，法务评审还没开始，项目延期到明年2月。
```

预期：出现抽取卡、风险卡、结局卡和通知卡；商机有 4 次拜访；每个分析帧有 2 条策略；可在风险/结局/策略/情境复测页面查看。

## 服务端口

| 服务 | 端口 |
|---|---:|
| 前端 | 5173 |
| Agent A | 8787 |
| Agent B | 8000 |
| 对话编排 | 8788 |
| 数据服务 | 8790 |
| PostgreSQL | 5432 |

停止：双击 `停止全部.bat`（或 `stop_all.bat`）。

## 注意

- 新商机分析会调用 DeepSeek，产生 token 费用；
- 启动失败时查看 `.run\logs\`；`start_all.ps1` 会等待 PostgreSQL 真正可连接后再启动其他服务；
- 当前为本地开发环境，未加登录鉴权，不要直接暴露公网。
