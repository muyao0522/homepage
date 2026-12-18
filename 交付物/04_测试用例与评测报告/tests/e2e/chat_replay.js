// 在真实前端对话窗口里，把一个案例的拜访逐条发出去，并记录每一步痕迹。
// 用法：node tests/e2e/chat_replay.js [case_01|case_02|...|case_09]
const fs = require('fs')
const path = require('path')
const { spawnSync } = require('child_process')

const args = process.argv.slice(2)
const CLEAN = args.includes('--clean')
const CASE = args.find((item) => !item.startsWith('--')) || 'case_01'
const REPO = path.resolve(__dirname, '..', '..')
const FE = path.join(REPO, '前端', '商机顾问系统_20261201', 'frontend')
const { chromium } = require(path.join(FE, 'node_modules', 'playwright'))

if (CLEAN) {
  const python = path.join(REPO, '数据库', '.venv', 'Scripts', 'python.exe')
  const result = spawnSync(python, [path.join(REPO, 'tests', 'e2e', 'clean_chat_data.py')], {
    stdio: 'inherit',
    env: { ...process.env, PGPASSWORD: process.env.PGPASSWORD || 'postgres' },
  })
  if (result.status !== 0) {
    console.error('清理失败，停止回放')
    process.exit(1)
  }
}

const DATA = path.join(REPO, '测试数据', '北科大_商机风险诊断_学生包_V3_6+2', '01_训练集', CASE, 'features.jsonl')
const OUT = path.join(REPO, 'runs', `chat_replay_${CASE}`)
const SHOTS = path.join(OUT, 'shots')
fs.mkdirSync(SHOTS, { recursive: true })

const BASE = 'http://127.0.0.1:5173'

// 与前端 mocks/uiMeta.ts 保持一致，仅用于展示名
const UI_META = {
  case_01: ['研发数据MCP平台', '华东智造集团'],
  case_02: ['研发数据中台升级', '中新科技股份'],
  case_03: ['研发知识库试点', '海辰生物'],
  case_04: ['研发数据治理项目', '北辰医药'],
  case_05: ['研发数据安全接入', '恒远制造'],
  case_06: ['研发数据平台一期', '星海装备'],
  case_08: ['研发数据平台二期', '天工精创'],
  case_09: ['研发数据平台扩展', '华盛电子'],
}
const [CASE_NAME, CUSTOMER] = UI_META[CASE] || [CASE, '待补充']

function loadRows() {
  return fs
    .readFileSync(DATA, 'utf8')
    .split(/\r?\n/)
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line))
}

function messageText(row, index) {
  const evidences = (row.changes || [])
    .map((change) => String(change.evidence || '').trim())
    .filter(Boolean)
  const tail = evidences.join(' ')
  if (index === 0) {
    return `商机：${CASE_NAME}，客户：${CUSTOMER}，${row.date} 拜访。${tail}`
  }
  return `给这个商机补充拜访，${row.date}。${tail}`
}

function short(text, limit = 46) {
  return text.length <= limit ? text : `${text.slice(0, limit)}…`
}

;(async () => {
  const rows = loadRows()
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()

  const consoleErrors = []
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text().slice(0, 200))
  })

  const trace = []
  const milestones = new Set([1, 2, 10, 20, 35, 50, rows.length])
  let caseId = ''

  await page.goto(`${BASE}/chat`, { waitUntil: 'domcontentloaded', timeout: 60000 })
  await page.getByTestId('chat-new').click()
  await page.waitForTimeout(800)

  const composer = page.getByTestId('chat-composer')
  const send = page.getByTestId('chat-send')

  for (let i = 0; i < rows.length; i++) {
    const row = rows[i]
    const text = messageText(row, i)
    const started = Date.now()

    const waitResponse = page.waitForResponse(
      (response) =>
        response.url().includes('/api/chat/sessions/') &&
        response.request().method() === 'POST' &&
        response.url().includes('/messages'),
      { timeout: 90000 },
    )
    await composer.fill(text)
    await send.click()

    let entry = { visit: i + 1, date: row.date, textLength: text.length, text: short(text) }
    try {
      const response = await waitResponse
      const body = await response.json()
      const cards = (body.messages || []).filter((m) => m.payload).map((m) => ({ type: m.type, payload: m.payload }))
      const note = [...cards].reverse().find((c) => c.type === 'notification_card')?.payload
      const risk = [...cards].reverse().find((c) => c.type === 'risk_card')?.payload
      const outcome = [...cards].reverse().find((c) => c.type === 'outcome_card')?.payload
      const clarify = [...cards].reverse().find((c) => c.type === 'clarification_card')?.payload

      entry = {
        ...entry,
        status: response.status(),
        action: note?.action ?? null,
        caseId: note?.caseId ?? null,
        seq: note?.seq ?? null,
        detailUrl: note?.detailUrl ?? null,
        riskMock: risk?.mock ?? null,
        topRisk: risk?.topRisk ?? null,
        outcome: outcome?.predOutcome ?? null,
        probWin: outcome?.probWin ?? null,
        outcomeMock: outcome?.mock ?? null,
        clarification: clarify?.questions ?? null,
      }
      if (note?.caseId) caseId = note.caseId
    } catch (error) {
      entry = { ...entry, status: 'ERROR', error: String(error).slice(0, 200) }
    }
    entry.ms = Date.now() - started
    trace.push(entry)

    if (milestones.has(i + 1)) {
      await page.waitForTimeout(300)
      await page.screenshot({ path: path.join(SHOTS, `visit-${String(i + 1).padStart(2, '0')}.png`) })
    }
    if ((i + 1) % 10 === 0 || i + 1 === rows.length) {
      process.stdout.write(`[${CASE}] 已发送 ${i + 1}/${rows.length}（seq ${entry.seq ?? '-'}，${entry.action ?? entry.status}）\n`)
    }
  }

  let detail = {}
  if (caseId) {
    const snapshots = await page.request.get(`${BASE}/api/chat/cases/${caseId}/snapshots`)
    const snapBody = await snapshots.json()
    detail = {
      caseId,
      snapshotCount: (snapBody.snapshots || []).length,
      latest: snapBody.snapshots?.[snapBody.snapshots.length - 1]?.seq ?? null,
    }
    await page.goto(`${BASE}/opportunities/${caseId}/risks?at=${detail.latest ?? 1}`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(3500)
    await page.screenshot({ path: path.join(SHOTS, 'detail-final.png') })
  }

  const summary = {
    sourceCase: CASE,
    caseId,
    visits: rows.length,
    created: trace.filter((t) => t.action === 'created_opportunity').length,
    appended: trace.filter((t) => t.action === 'appended_visit').length,
    clarifications: trace.filter((t) => t.clarification).length,
    errors: trace.filter((t) => t.status === 'ERROR').length,
    riskReal: trace.filter((t) => t.riskMock === false).length,
    outcomeReal: trace.filter((t) => t.outcomeMock === false).length,
    outcomeDistribution: trace.reduce((acc, t) => {
      if (t.outcome) acc[t.outcome] = (acc[t.outcome] || 0) + 1
      return acc
    }, {}),
    totalMs: trace.reduce((sum, t) => sum + (t.ms || 0), 0),
    detail,
    consoleErrors: consoleErrors.slice(0, 8),
  }

  fs.writeFileSync(path.join(OUT, 'trace.json'), JSON.stringify({ summary, trace }, null, 2), 'utf8')

  const lines = [
    `# ${CASE} 对话回放痕迹`,
    '',
    `- 数据：${path.relative(REPO, DATA)}（${rows.length} 条拜访）`,
    `- 商机：\`${caseId || '(未创建)'}\``,
    `- 结果：新建 ${summary.created} 次、追加 ${summary.appended} 次、澄清 ${summary.clarifications} 次、异常 ${summary.errors} 次`,
    `- 风险卡真实来源：${summary.riskReal}/${rows.length}；结局卡真实来源：${summary.outcomeReal}/${rows.length}`,
    `- 后端快照：${detail.snapshotCount ?? '-'} 条（最新 seq ${detail.latest ?? '-'}）`,
    '',
    '| # | 日期 | 动作 | seq | 主风险 | 结局 | 耗时 ms | 消息摘要 |',
    '| ---: | --- | --- | ---: | --- | --- | ---: | --- |',
    ...trace.map(
      (t) =>
        `| ${t.visit} | ${t.date} | ${t.action ?? t.status} | ${t.seq ?? '-'} | ${t.topRisk ?? '-'} | ${t.outcome ?? '-'}${t.outcomeMock ? '(兜底)' : ''} | ${t.ms} | ${t.text.replace(/\|/g, '／')} |`,
    ),
  ]
  fs.writeFileSync(path.join(OUT, 'trace.md'), lines.join('\n'), 'utf8')

  console.log(JSON.stringify(summary, null, 2))
  await browser.close()
})().catch((error) => {
  console.error('REPLAY_FAILED', error && error.stack ? error.stack : error)
  process.exit(1)
})
