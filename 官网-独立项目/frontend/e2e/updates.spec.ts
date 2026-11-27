import { expect, test } from 'playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('**/api/public/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    const data = path.endsWith('/site') ? { siteName: 'DT 企业智能管理系统', logo: 'DT', description: '企业智能管理系统' }
      : path.endsWith('/navigation') ? [{ path: '/updates', title: '更新中心', enabled: true, sort: 7 }, { path: '/contact', title: '联系我们', enabled: true, sort: 8 }]
      : path.includes('/pages/') ? { title: path.endsWith('/updates') ? '版本更新' : '', blocks: [] }
      : path.endsWith('/resources') ? { resources: [], faqs: [] }
      : path.endsWith('/releases') ? [
        { id: 1, version: '2.4.0', title: 'DTCall 2.4.0 稳定版', summary: '新增客户跟进提醒功能', packageUrl: '/downloads/dtcall-2.4.0.zip', packageName: 'dtcall-2.4.0.zip', checksum: 'a'.repeat(64), checksumType: 'sha256', packageSize: 1048576, platform: 'linux-docker-x64', build: '20261127.123', releaseNotesMarkdown: '# DTCall 2.4.0\n\n- 新增客户跟进提醒功能\n- 修复合同回款统计异常', status: 'published', publishedAt: '2026-11-27T10:00:00Z' },
        { id: 2, version: '2.3.0', title: 'DTCall 2.3.0 稳定版', summary: '优化财务报表筛选', packageUrl: '/downloads/dtcall-2.3.0.zip', checksum: 'b'.repeat(64), checksumType: 'sha256', releaseNotesMarkdown: '- 优化财务报表筛选', status: 'published', publishedAt: '2026-11-20T10:00:00Z' }
      ]
      : []
    await route.fulfill({ json: { code: 200, data } })
  })
})

test('更新日志提供桌面与移动主导航、完整版本详情和安装包校验', async ({ page }) => {
  await page.goto('/updates')
  const desktop = test.info().project.name === 'chromium'
  const navigation = desktop ? page.getByRole('navigation', { name: '官网主导航' }) : page.getByRole('navigation', { name: '官网移动导航' })
  if (!desktop) await page.getByLabel('官网菜单').press('Enter')
  const navLink = navigation.getByRole('link', { name: '更新日志' })
  await expect(navLink).toHaveAttribute('href', '/updates')
  await expect(navLink).toHaveAttribute('aria-current', 'page')
  if (!desktop) await page.getByLabel('官网菜单').press('Enter')
  await expect(page.getByRole('heading', { name: '更新日志', level: 1 })).toBeVisible()
  await expect(page.locator('.update-entry')).toHaveCount(2)
  await expect(page.locator('.update-entry').first()).toContainText('2.4.0')
  await expect(page.locator('.release-notes').first()).toContainText('新增客户跟进提醒功能')
  await expect(page.locator('.release-notes').first()).toContainText('修复合同回款统计异常')
  await expect(page.locator('.update-checksum').first()).toContainText('a'.repeat(64))
  await expect(page.getByRole('link', { name: '获取更新包' }).first()).toHaveAttribute('href', '/downloads/dtcall-2.4.0.zip')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(await page.evaluate(() => innerWidth))
  await page.screenshot({ path: `test-results/updates-${test.info().project.name}.png`, fullPage: true })
})

test('空更新日志不显示虚构版本或下载链接', async ({ page }) => {
  await page.route('**/api/public/releases', (route) => route.fulfill({ json: { code: 200, data: [] } }))
  await page.goto('/updates')
  await expect(page.getByText('暂无已发布版本。')).toBeVisible()
  await expect(page.locator('.update-entry')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '获取更新包' })).toHaveCount(0)
})
