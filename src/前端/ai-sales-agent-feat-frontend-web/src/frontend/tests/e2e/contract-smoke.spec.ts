import { expect, test } from '@playwright/test'

const BASE = 'http://127.0.0.1:5174'
const URLS = {
  opportunities: `${BASE}/opportunities`,
  risks: `${BASE}/opportunities/case_01/risks?at=20`,
  outcome: `${BASE}/opportunities/case_01/outcome?at=20`,
  strategy: `${BASE}/opportunities/case_01/strategy?at=20`,
  scenario: `${BASE}/opportunities/case_01/scenario?at=20`,
  settings: `${BASE}/settings/models`,
}

test.skip(
  process.env.CONTRACT_SMOKE !== '1',
  '需要先启动契约模式：npm run dev -- --mode contract --port 5174',
)

test('契约模式：商机列表与风险页使用 Agent A 数据', async ({ page }) => {
  await page.goto(URLS.opportunities)
  await expect(page.getByRole('heading', { name: '我的商机' })).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('.el-table__body-wrapper tbody tr')).toHaveCount(8)

  await page.goto(URLS.risks)
  await expect(page.getByRole('heading', { name: '五类风险' })).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('.risk-nav-item')).toHaveCount(5)
  await expect(page.getByText('现状判断')).toBeVisible()
})

test('结局页：Agent B 结局卡片、模式控件与本地趋势', async ({ page }) => {
  await page.goto(URLS.outcome)

  await expect(page.getByText('Agent B · rule', { exact: true })).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('.outcome-value')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('预测依据')).toBeVisible()
  await expect(page.getByText('赢单概率趋势（本地推演）')).toBeVisible()
  await expect(page.locator('.mode-control')).toBeVisible()
})

test('结局页：切换 LLM 模式后仍能生成', async ({ page }) => {
  await page.goto(URLS.outcome)
  await expect(page.locator('.outcome-value')).toBeVisible({ timeout: 20_000 })

  const mode = page.locator('.mode-control')
  await mode.locator('.el-switch').click()
  await expect(mode.getByText('约 18–23 秒，超时 65 秒')).toBeVisible()
  await expect(page.locator('.outcome-value')).toBeVisible({ timeout: 20_000 })
})

test('策略页：Agent B v2 主风险、A/B 对比与下一次拜访', async ({ page }) => {
  await page.goto(URLS.strategy)

  await expect(page.getByText('Agent B · strategy_bundle_v2', { exact: true })).toBeVisible({
    timeout: 20_000,
  })
  await expect(page.getByText('主风险（Agent B 判定）')).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('.strategy-card')).toHaveCount(2)
  await expect(page.getByText('A/B 对比')).toBeVisible()
  await expect(page.getByText('下一次拜访（策略')).toBeVisible()
  await expect(page.getByText('事实边界')).toBeVisible()
})

test('复测页：what-if 预设、结局对比与风险差异', async ({ page }) => {
  await page.goto(URLS.scenario)
  await expect(page.getByRole('heading', { name: '情境复测' })).toBeVisible({ timeout: 20_000 })

  // 打开「对比结局」开关
  await page.locator('.form-panel .el-switch').last().click()
  await page.getByRole('button', { name: '预算获批' }).click()

  await expect(page.getByText('复测结果')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('budget_approved')).toBeVisible()
  await expect(page.getByText('契约替身：模拟风险条件变化')).toBeVisible()
  await expect(page.getByText('变体后的策略')).toBeVisible()
  await expect(page.locator('.outcome-row')).toBeVisible()
})

test('模型设置：Agent B 健康检查可用', async ({ page }) => {
  await page.goto(URLS.settings)

  const card = page.locator('.health-card')
  await expect(card.getByText('Agent B 服务状态')).toBeVisible({ timeout: 20_000 })
  await expect(card.locator('.health-line')).toContainText('可用', { timeout: 20_000 })
  await expect(card.locator('.health-line')).toContainText('agent_b_result_v1')
})

test('错误态：Agent B 不可用时结局页展示重试', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('sg_contract_fail', 'agent_b'))
  await page.goto(URLS.outcome)

  await expect(page.getByText('结局生成失败')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('button', { name: '重试' })).toBeVisible()
  await expect(page.getByText('赢单概率趋势（本地推演）')).toBeVisible()
})

test('部分成功：结局失败但策略仍可展示', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('sg_contract_fail', 'outcome_only'))
  await page.goto(URLS.outcome)

  await expect(page.getByText('暂无法预测')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('契约替身：结局生成失败')).toBeVisible()

  await page.goto(URLS.strategy)
  await expect(page.getByText('主风险（Agent B 判定）')).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('.strategy-card')).toHaveCount(2)
})

test('错误态：what-if 超时展示失败与重试', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('sg_contract_fail', 'what_if'))
  await page.goto(URLS.scenario)
  await page.getByRole('button', { name: '预算获批' }).click()

  await expect(page.getByText('复测失败')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('button', { name: '重试' })).toBeVisible()
})
