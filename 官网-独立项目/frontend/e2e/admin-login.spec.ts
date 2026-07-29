import { expect, test } from 'playwright/test'

test('管理员可看到清晰的官网运营控制台登录入口', async ({ page }) => {
  await page.goto('/admin')

  await expect(page.getByRole('heading', { name: '官网运营控制台' })).toBeVisible()
  await expect(page.getByText('内容发布、线索跟进与站点治理', { exact: true })).toBeVisible()
  await expect(page.getByLabel('账号')).toBeVisible()
  await expect(page.getByLabel('密码')).toBeVisible()
  await expect(page.getByRole('button', { name: '进入工作台' })).toBeVisible()
})
