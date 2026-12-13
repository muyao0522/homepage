# 商机顾问 · 前端（Vue 3）

北科大-EBG-销售顾问 Agent 的 Web 演示前端。当前版本使用官方 8 组开发案例的 `features.jsonl`，分析结果由前端规则 Mock 生成，用于先把页面、交互和数据口径跑通；后续接入后端 API 时替换 `mocks/` 数据层即可。

## 技术栈

- Vue 3 + TypeScript + Vite
- Vue Router 4 + Pinia + pinia-plugin-persistedstate
- Element Plus（按需引入）
- ECharts + vue-echarts
- Zod（官方 schema 的读取校验）
- Vitest（单元测试）

## 快速开始

```bash
npm install
npm run dev
```

默认地址：http://127.0.0.1:5173

## 常用命令

| 命令                    | 作用                                    |
| ----------------------- | --------------------------------------- |
| `npm run dev`           | 本地开发                                |
| `npm run build`         | 类型检查 + 生产构建 + 密钥/金标扫描     |
| `npm run preview`       | 预览构建产物                            |
| `npm run type-check`    | `vue-tsc` 类型检查                      |
| `npm run lint`          | ESLint                                  |
| `npm run lint:fix`      | ESLint 自动修复                         |
| `npm run format`        | Prettier 格式化                         |
| `npm run format:check`  | Prettier 检查                           |
| `npm run test:unit`     | Vitest 单元测试                         |
| `npm run test:e2e`      | Playwright E2E（默认使用本机 Edge）     |
| `npm run check:secrets` | 扫描构建产物中的 API Key / Bearer Token |
| `npm run check:no-gold` | 扫描训练标签与冻结答案引用              |
| `npm run ci`            | lint + type-check + 单测 + 构建         |

## 质量门禁

- `npm run build` 会依次执行 `vue-tsc`、`vite build`、`check:secrets`、`check:no-gold`。
- Playwright 使用系统 Edge（`channel: 'msedge'`），避免额外下载 Chromium。
- 如果机器没有 Edge，可执行 `npx playwright install chromium`，并把 `playwright.config.ts` 的 `channel` 去掉。
- E2E 覆盖：商机列表 → 风险 → 证据 → 策略 → 复测 → 导出、模型设置连接测试、信息不足案例、新建/追加拜访、编辑/删除拜访、编辑/删除商机、对话创建商机。

## 页面

| 路由                                      | 说明                                          |
| ----------------------------------------- | --------------------------------------------- |
| `/chat`                                   | 对话窗口（新建 / 选择会话）                   |
| `/chat/:sessionId`                        | 指定会话的对话窗口                            |
| `/workbench`                              | 已废弃，自动跳转 `/opportunities`             |
| `/opportunities`                          | 我的商机列表（搜索 / 阶段筛选 / 新建）        |
| `/cases/new`                              | 新建商机：手动录入或上传 FeatureRecord        |
| `/opportunities/:caseId`                  | 详情入口，默认跳转五类风险                    |
| `/opportunities/:caseId/risks`            | 五类风险（默认详情页）                        |
| `/opportunities/:caseId/visits`           | 自定义商机：拜访管理（新增/编辑/删除）        |
| `/opportunities/:caseId/visits/new`       | 自定义商机：追加一次拜访                      |
| `/opportunities/:caseId/visits/:seq/edit` | 自定义商机：编辑指定一次拜访                  |
| `/opportunities/:caseId/evidence`         | 查看证据，定位 `seq` 原文                     |
| `/opportunities/:caseId/strategy`         | A/B 策略对比                                  |
| `/opportunities/:caseId/scenario`         | 情境复测与 diff                               |
| `/opportunities/:caseId/timeline`         | 跟进时间线                                    |
| `/opportunities/:caseId/outcome`          | 结局预测与概率趋势                            |
| `/opportunities/:caseId/trajectory`       | 五类风险轨迹热力图                            |
| `/evals`                                  | 评测报告（导入 JSON）                         |
| `/settings/models`                        | 模型设置：国内 Provider、连接测试、当前模型   |
| `/visits`                                 | 拜访计划（新建 / 编辑 / 完成 / 删除，需后端） |

详情页共享全局“截至第 N 次”控件，URL 通过 `?at=` 记录，`?risk=` 与 `?record=` 用于定位。

## 数据与口径

- 8 组案例共 458 条轨迹：6 组训练 + 2 组测试。
- 数据集划分属于内部信息，只在代码、README 与评测逻辑中使用，不在产品界面展示。
- 五类风险键：`budget / decision_chain / competition / timeline / relationship`。
- 状态：`present / uncertain / absent`；等级：`low / medium / high / critical`。
- 结局：`赢单 / 丢单 / 停滞 / 暂停 / 延期`，`prob_win` 可为空。
- `changes[].old/new` 可能是 `string`、`string[]`、`{角色: 态度}` 或 `null`，由 `ChangeValueView` 统一渲染。
- 证据按 `seq + field + quote` 展示，并在前端校验“原文可定位 / 引用越界 / 未找到”。

## 新建商机

`/cases/new` 支持两种输入：

1. **手动录入**：填写商机名称、客户、日期、阶段，以及 `changes[]`（field/label/old/new/evidence）和 `new_facts[]`。
2. **上传 JSON / JSONL**：适合已有完整轨迹，一次只允许一个 `case_id`，且必须以 `custom_` 开头。

保存后：

- 数据写入浏览器 `localStorage`（`sg_custom_cases_v1`），不上传后端。
- 自动进入详情页，用本地规则 Mock 生成分析与结局。
- 官方案例仍走 `caseService` / 后端；自定义案例在 `analysisService` 中自动走本地 Mock。
- 自定义商机详情页提供“拜访管理”：可新增、编辑、删除拜访；`seq` 自动递增或重排，`cadence` 自动计算，保存后生成新快照。
- 详情页“更多”菜单支持编辑商机（名称/客户）和删除商机；删除后跳回商机列表。
- 删除拜访时若删空，会一并删除该自定义商机。
- 官方案例是只读数据，不能新增、编辑或删除拜访，也不能编辑或删除商机。
- 自由文本自动抽取（自然语言 → `FeatureRecord`）尚未做，需要后端提供 `normalize` 接口；当前只接受结构化输入或 JSON。

## 接入风险诊断 Agent

前端已提供真实接口适配层 [riskAgent.ts](src/api/riskAgent.ts)，按队友《前后端接口规范》对接风险诊断 Agent。

1. 启动后端（默认 8787）：

   ```bash
   python -m app.api_server --port 8787
   ```

2. 配置 `.env` 并重启前端：

   ```bash
   VITE_USE_MOCK=false
   VITE_API_BASE_URL=
   VITE_RISK_API_TARGET=http://127.0.0.1:8787
   ```

   开发服务器会把 `/api` 代理到 `VITE_RISK_API_TARGET`，避免跨域。

3. 切换后的行为：
   - 官方案例列表、轨迹、风险快照、证据来自 Agent A；`/frames` 会在前端补齐 `stage_before` 与 `cadence`。
   - 结局、策略、复测来自 Agent B（`/api/agent-b/*`）；可在结局/策略页切换快速/LLM 模式。
   - 自定义商机仍走本地 `localStorage` + 本地 Mock，并标注“未经后端判定”。
   - 趋势图与历史仍为本地推演，页面已标注。

### 无后端时的契约替身

后端未就绪时，可用内置契约替身验证真实适配层：

```bash
VITE_USE_MOCK=false
VITE_USE_CONTRACT_MOCK=true
```

- 官方案例、帧、快照、证据按 Agent A 契约，由本地 8 组数据 + 规则分析生成。
- Agent B `/generate` 使用官方样例；`/what-if` 用预设模拟风险变化。
- 仅用于验证前端适配层与页面，不代表真实模型效果；真实联调时关闭。

本地冒烟（两个终端）：

```bash
# 终端 1
npm run dev -- --mode contract --port 5174

# 终端 2（PowerShell）
$env:CONTRACT_SMOKE='1'; npx playwright test tests/e2e/contract-smoke.spec.ts
```

已知接口缺口：无全量快照批量接口（按 `seq` 逐个请求）、`/frames` 不返回原始 `new` 结构、`POST /api/cases` 返回 501、追加帧仅内存叠加。详见规划文档 §9.6。

## 对话窗口与编排后端（M2）

对话窗口默认走本地 Mock；打开后端开关后，一句话由编排后端解析、落库并调用 Agent A/B。

```bash
# 1) 启动编排后端（FastAPI，8788），详见 src/backend/README.md
cd src/backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8788

# 2) 前端开启后端模式（.env.local）
VITE_USE_CHAT_BACKEND=true
VITE_CHAT_BACKEND_TARGET=http://127.0.0.1:8788
```

- Vite 将 `/api/chat` 代理到 `VITE_CHAT_BACKEND_TARGET`，Key 仍只在后端。
- 开发环境可用 `.env.development.local` 固定开启后端（本仓库已提供），避免每次手动加环境变量。
- 后端模式：会话、消息、商机、拜访、快照存入 SQLite；商机 ID 为 `opp_YYYYMMDD_xxxx`。
- 自由文本抽取：后端配置 DeepSeek（`CHAT_EXTRACTOR` / `CHAT_LLM_*`）后由模型解析；未配置 Key 时用规则兜底，低置信度或指向不明时先出澄清卡。
- 本地模式（默认 `false`）：沿用 IndexedDB + 本地 Mock，不影响现有演示。
- 卡片标记：抽取卡显示「后端抽取」；风险/结局卡显示「Agent A / Agent B」，Agent 不可用时显示「本地兜底」。
- 对话商机（`opp_`）会合并进商机列表；详情页当前仍用前端本地分析生成展示，后端快照接口 `/api/chat/cases/:id/snapshots` 已就绪，待后续接入。
- 对话内暂不支持修改/删除拜访，仍走详情页的拜访管理；附件输入为占位。

## Mock 说明

- `src/mocks/features/` 是官方开放的 8 组 `features.jsonl`。
- `src/mocks/uiMeta.ts` 提供演示用的商机名称与客户名称，界面统一标记“演示”；`case_id` 仍是官方数据主键。
- `src/mocks/analyzer.ts` 是规则 Mock：关键词命中 + 风险等级 + 结局概率，**不代表最终模型效果**。
- 训练标签（`risk_labels` / `outcome_labels`）没有进入项目和生产构建；需要本地对照时放 `_local/`，该目录已被 `.gitignore` 忽略。
- 冻结案例不在仓库中，也不得出现在截图或部署产物里。

## 导出

详情页右上角「导出」支持：

- `risk_predictions.jsonl`：每行一个 `RiskSnapshot`
- `outcome_predictions.csv`：`case_id,seq,pred_outcome,prob_win`
- Markdown 分析报告

导出前会做基础 schema 校验。**前端导出仅用于核对与演示，最终提交以 `run_pipeline.py` 产物为准。**

## 模型接入

默认内置常用国内模型 Provider：

- DeepSeek
- 通义千问（DashScope 兼容模式）
- 智谱 GLM
- Moonshot Kimi
- 火山方舟豆包
- 百川智能
- MiniMax
- 自定义 OpenAI-compatible 接口

`/settings/models` 支持选择厂商、模型、Base URL、temperature、maxTokens，并测试连接。模型注册表在 `src/config/modelProviders.ts`，后续增加厂商只需追加一项。

### API Key 安全

- 推荐由后端环境变量提供 Key（`useServerKey=true`），前端只做配置与测试。
- 会话级 Key 只保存在 `sessionStorage`，关闭页面即清空；不写 `localStorage`。
- Key 不会进入 URL、日志、导出文件或构建产物。
- `VITE_USE_MOCK=true` 时连接测试为模拟结果，不会真实调用模型。
- 开启对话后端（`VITE_USE_CHAT_BACKEND=true`）后，“测试连接”会经 8788 真实调用所选模型；失败会显示具体错误码（如 `MODEL_AUTH_FAILED`）。
- 前端不直连模型厂商，真实调用由 Python 后端 ModelGateway 完成。

## 接入后端

数据访问已收敛到 `src/api/services.ts`，页面不再直接引用 `mocks/`：

- `VITE_USE_MOCK=true`（默认）：案例、分析、策略、复测全部走本地规则 Mock。
- `VITE_USE_MOCK=false`：走真实接口。

真实接口约定：

| 方法 | 路径                      | 说明                               |
| ---- | ------------------------- | ---------------------------------- |
| GET  | `/api/cases`              | 案例列表                           |
| GET  | `/api/cases/:id/features` | 原始轨迹                           |
| GET  | `/api/analysis/:caseId`   | 读取缓存分析（404 视为未缓存）     |
| POST | `/api/analysis`           | `{ caseId }`，运行分析             |
| POST | `/api/strategy`           | `{ caseId, seq, risk }`，生成策略  |
| POST | `/api/scenario`           | `{ caseId, seq, patch }`，条件复测 |
| GET  | `/api/evals/summary`      | 评测汇总                           |

所有响应继续经过 `src/api/schemas.ts` 的 Zod 校验；错误统一转成 `ApiError`（含 `code`、`requestId`、`status`）。

## 已知限制

- 登录、权限、真实 CRM、移动端适配不在范围内。
- 策略与评测页依赖后端/算法产物；当前策略为 Mock，评测页需要手动导入 JSON。
- 商机名称、客户名称为 `ui-meta` 演示数据；金额、预计签约时间不在官方数据中，暂不展示，避免伪造事实。
