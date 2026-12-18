import { expect, test } from '@playwright/test'

test('商机列表 → 风险 → 证据 → 策略 → 复测 → 导出', async ({ page }) => {
  await page.goto('/opportunities')
  await expect(page.getByRole('heading', { name: '我的商机' })).toBeVisible()
  await expect(page.locator('.el-table__body-wrapper tbody tr')).toHaveCount(8)
  await expect(page.getByText('case_01').first()).toBeVisible()

  await page.goto('/opportunities/case_01/risks?at=20')
  await expect(page.getByRole('heading', { name: '五类风险' })).toBeVisible()
  await expect(page.locator('.risk-nav-item')).toHaveCount(5)
  await expect(page.getByText('现状判断')).toBeVisible()

  await page.getByRole('button', { name: '查看相关证据' }).click()
  await expect(page.getByRole('heading', { name: '查看证据' })).toBeVisible()
  await expect(page.locator('.panel-title')).toContainText('证据详情')

  await page.goto('/opportunities/case_01/strategy?at=20')
  await expect(page.getByRole('heading', { name: '策略对比' })).toBeVisible()
  await expect(page.locator('.strategy-card')).toHaveCount(2)
  await expect(page.locator('.compare-table')).toBeVisible()

  await page.goto('/opportunities/case_01/scenario?at=20')
  await page.getByRole('button', { name: '预算获批' }).click()
  await expect(page.getByText('变化的风险（1）')).toBeVisible()
  await expect(page.getByText('未变化的风险（4）')).toBeVisible()

  await page.getByRole('button', { name: '导出' }).click()
  await expect(page.getByText('Schema 校验通过，可导出。')).toBeVisible()
  await expect(page.getByText('风险 JSONL 预览（前 3 行）')).toBeVisible()
})

test('模型设置：未配置报错 → 输入 Key → 连接成功 → 保存', async ({ page }) => {
  await page.goto('/settings/models')
  await expect(page.getByRole('heading', { name: '模型设置' })).toBeVisible()
  await expect(page.getByText('DeepSeek', { exact: true }).first()).toBeVisible()
  await expect(page.getByText('通义千问', { exact: true }).first()).toBeVisible()

  await page.getByRole('button', { name: '测试连接' }).click()
  await expect(page.getByText('连接失败')).toBeVisible()
  await expect(page.getByText('MODEL_AUTH_FAILED')).toBeVisible()

  await page.getByPlaceholder('粘贴 API Key').fill('sk-test-123456')
  await page.getByRole('button', { name: '测试连接' }).click()
  await expect(page.getByText('连接成功（Mock 模式，不会真实调用模型）')).toBeVisible()

  await page.getByRole('button', { name: '保存并启用' }).click()
  await expect(page.getByText('已保存并启用当前模型配置')).toBeVisible()
  await expect(page.locator('.status-pill')).toContainText('DeepSeek')
})

test('信息不足案例仍可加载并展示五类风险', async ({ page }) => {
  await page.goto('/opportunities/case_08/risks?at=10')
  await expect(page.getByRole('heading', { name: '五类风险' })).toBeVisible()
  await expect(page.locator('.risk-nav-item')).toHaveCount(5)
})

test('新建商机：手动录入并进入风险页', async ({ page }) => {
  await page.goto('/cases/new')
  await page.getByPlaceholder('例如 研发数据 MCP 平台').fill('测试商机')
  await page.getByPlaceholder('field，例如 budget.status').fill('budget.status')
  await page.getByPlaceholder('label，例如 预算状态').fill('预算状态')
  await page.getByPlaceholder('new（必填）').fill('预算待批')
  await page.getByPlaceholder(/证据原文/).fill('客户说预算还在审批，预计下个月上会。')
  await page.getByRole('button', { name: '保存并分析' }).click()

  await expect(page).toHaveURL(/\/opportunities\/custom_.*\/risks\?at=1/)
  await expect(page.getByRole('heading', { name: '测试商机' })).toBeVisible()
  await expect(page.getByText('自定义').first()).toBeVisible()
  await expect(page.getByRole('heading', { name: '五类风险' })).toBeVisible()
})

async function createCustomCase(page: import('@playwright/test').Page, name: string) {
  await page.goto('/cases/new')
  await page.getByPlaceholder('例如 研发数据 MCP 平台').fill(name)
  await page.getByPlaceholder('field，例如 budget.status').fill('budget.status')
  await page.getByPlaceholder('label，例如 预算状态').fill('预算状态')
  await page.getByPlaceholder('new（必填）').fill('预算待批')
  await page.getByPlaceholder(/证据原文/).fill('客户说预算还在审批。')
  await page.getByRole('button', { name: '保存并分析' }).click()
  await expect(page).toHaveURL(/\/opportunities\/custom_.*\/risks\?at=1/)
}

test('自定义商机可以追加拜访并生成新快照', async ({ page }) => {
  await page.goto('/cases/new')
  await page.getByPlaceholder('例如 研发数据 MCP 平台').fill('追加拜访测试')
  await page.getByPlaceholder('field，例如 budget.status').fill('budget.status')
  await page.getByPlaceholder('label，例如 预算状态').fill('预算状态')
  await page.getByPlaceholder('new（必填）').fill('预算待批')
  await page.getByPlaceholder(/证据原文/).fill('客户说预算还在审批。')
  await page.getByRole('button', { name: '保存并分析' }).click()
  await expect(page).toHaveURL(/\/opportunities\/custom_.*\/risks\?at=1/)

  await page.getByRole('button', { name: '拜访管理' }).click()
  await expect(page.getByRole('heading', { name: '拜访管理' })).toBeVisible()
  await page.getByRole('button', { name: '新增拜访' }).click()
  await expect(page.getByRole('heading', { name: '新增拜访' })).toBeVisible()
  await page.getByPlaceholder('field，例如 budget.status').fill('decision.chain')
  await page.getByPlaceholder('label，例如 预算状态').fill('决策链路')
  await page.getByPlaceholder('new（必填）').fill('新增采购负责人参与评审')
  await page.getByPlaceholder(/证据原文/).fill('客户新增了采购负责人参与评审。')
  await page.getByRole('button', { name: '保存拜访' }).click()

  await expect(page).toHaveURL(/\/opportunities\/custom_.*\/risks\?at=2/)
  await expect(page.getByRole('heading', { name: '五类风险' })).toBeVisible()
})

test('编辑拜访：修改变更后保存', async ({ page }) => {
  await createCustomCase(page, '编辑拜访测试')

  await page.getByRole('button', { name: '拜访管理' }).click()
  await expect(page.getByRole('heading', { name: '拜访管理' })).toBeVisible()
  await page
    .getByRole('row', { name: /第 1 次/ })
    .getByRole('button', { name: '编辑' })
    .click()

  await expect(page.getByRole('heading', { name: '编辑拜访' })).toBeVisible()
  await page.getByPlaceholder('new（必填）').fill('预算已获批')
  await page.getByRole('button', { name: '保存修改' }).click()

  await expect(page).toHaveURL(/\/opportunities\/custom_.*\/risks\?at=1/)
  await expect(page.getByRole('heading', { name: '五类风险' })).toBeVisible()
})

test('删除拜访：确认后重新编号', async ({ page }) => {
  await createCustomCase(page, '删除拜访测试')

  await page.getByRole('button', { name: '拜访管理' }).click()
  await page.getByRole('button', { name: '新增拜访' }).click()
  await page.getByPlaceholder('field，例如 budget.status').fill('decision.chain')
  await page.getByPlaceholder('label，例如 预算状态').fill('决策链路')
  await page.getByPlaceholder('new（必填）').fill('新增采购负责人')
  await page.getByPlaceholder(/证据原文/).fill('客户新增了采购负责人。')
  await page.getByRole('button', { name: '保存拜访' }).click()
  await expect(page).toHaveURL(/\/opportunities\/custom_.*\/risks\?at=2/)

  await page.getByRole('button', { name: '拜访管理' }).click()
  await expect(page.locator('.el-table__body-wrapper tbody tr')).toHaveCount(2)

  page.once('dialog', (dialog) => void dialog.accept())
  await page
    .getByRole('row', { name: /第 1 次/ })
    .getByRole('button', { name: '删除' })
    .click()

  await expect(page.locator('.el-table__body-wrapper tbody tr')).toHaveCount(1)
  await expect(page.getByRole('row', { name: /第 1 次/ })).toBeVisible()
})

test('编辑商机：修改名称后标题更新', async ({ page }) => {
  await createCustomCase(page, '原商机名称')

  await page.getByRole('button', { name: '更多' }).hover()
  await page.getByText('编辑商机', { exact: true }).click()

  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('编辑商机').first()).toBeVisible()
  await dialog.getByPlaceholder('商机名称').fill('新商机名称')
  await dialog.getByRole('button', { name: '保存' }).click()

  await expect(page.getByRole('heading', { name: '新商机名称' })).toBeVisible()
})

test('删除商机：确认后返回商机列表', async ({ page }) => {
  await createCustomCase(page, '待删除商机')

  await page.getByRole('button', { name: '更多' }).hover()
  page.once('dialog', (dialog) => void dialog.accept())
  await page.getByText('删除商机', { exact: true }).click()

  await expect(page).toHaveURL(/\/opportunities$/)
})

test('结局页：Mock 模式展示本地结局卡片', async ({ page }) => {
  await page.goto('/opportunities/case_01/outcome?at=20')

  await expect(page.getByRole('heading', { name: '结局预测' })).toBeVisible()
  await expect(page.locator('.outcome-value')).toBeVisible()
  await expect(page.getByText('Mock 规则', { exact: true })).toBeVisible()
  await expect(page.getByText('最近快照：')).toBeVisible()
})
