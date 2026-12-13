import { expect, test } from '@playwright/test'

test('对话创建商机并生成风险、结局与提示', async ({ page }) => {
  await page.goto('/chat')
  await page.getByTestId('chat-new').click()
  await page
    .getByTestId('chat-composer')
    .fill('新建商机：某精密制造 MCP 平台，今天第一次拜访，客户说预算要推迟到下一季度')
  await page.getByTestId('chat-send').click()

  await expect(page.getByTestId('extraction-card')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByTestId('risk-card')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByTestId('outcome-card')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByTestId('notification-card')).toContainText('已创建商机', {
    timeout: 10_000,
  })
})
