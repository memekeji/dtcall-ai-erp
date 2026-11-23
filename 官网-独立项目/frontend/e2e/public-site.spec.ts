import { expect, test } from 'playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('**/api/public/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    const data = path.endsWith('/site') ? { siteName: 'DT 企业智能管理系统', logo: 'DT', company: '广州米姆信息科技有限公司', phone: '020-87581205/14737363737', email: 'sw@51miimu.com', address: '广州市天河区高普路38号405-415' }
      : path.endsWith('/navigation') ? [{ path: '/updates', title: '更新中心', enabled: true }, { path: '/product', title: '产品能力', enabled: true }]
      : path.includes('/pages/') ? { title: path.endsWith('/updates') ? '版本更新' : '', blocks: [] }
      : path.endsWith('/resources') ? { resources: [], faqs: [] }
      : path.endsWith('/releases') ? [{ id: 1, version: 'v2.4.0', title: '稳定版发布', summary: '更新日志', packageUrl: '/downloads/dt.zip', channel: 'stable' }]
      : []
    await route.fulfill({ json: { code: 200, data } })
  })
})

test('滚动展示真实界面，移动端与减少动态效果时按顺序展示', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('企业一体化智能管理平台')
  const desktop = test.info().project.name === 'chromium'
  const opening = page.locator('.opening-window')
  if (desktop) await expect(opening).toHaveCSS('transform', /matrix3d/)
  if (desktop) {
    const signal = page.locator('.stage-signal')
    await page.mouse.move(820, 420)
    await expect(signal).not.toHaveCSS('transform', 'none')
  }
  await page.getByRole('link', { name: '滚动探索' }).click()
  const stage = page.getByTestId('story-stage')
  const inlineShot = page.getByRole('img', { name: '企业网盘真实界面' })
  if (!desktop) {
    await expect(opening).toHaveCSS('transform', 'none')
    await expect(stage.locator('.story-screens')).toBeHidden()
    await expect(inlineShot).toBeVisible()
  } else {
    await expect(stage).toHaveCSS('position', 'sticky')
    await expect(stage).toHaveAttribute('data-active', '0')
    const chapters = page.getByRole('navigation', { name: '工作台章节' })
    await chapters.getByRole('link', { name: '企业网盘' }).focus()
    await page.keyboard.press('Enter')
    await expect(stage).toHaveAttribute('data-active', '1')
    await expect(chapters.getByRole('link', { name: '企业网盘' })).toHaveAttribute('aria-current', 'location')
    await expect(stage.locator('.story-progress')).toHaveCSS('opacity', '1')
    await page.getByRole('heading', { name: '交付进度总览' }).evaluate(element => element.scrollIntoView({ block: 'center', behavior: 'instant' }))
    await expect(stage).toHaveAttribute('data-active', '2')
    await page.getByRole('heading', { name: '管理层看板' }).evaluate(element => element.scrollIntoView({ block: 'center', behavior: 'instant' }))
    await expect(stage).toHaveAttribute('data-active', '0')
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await expect(stage.locator('.story-screens')).toBeHidden()
    await expect(inlineShot).toBeVisible()
  }
  await page.getByRole('navigation', { name: '工作台章节' }).getByRole('link', { name: '企业网盘' }).click()
  await expect(inlineShot).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(await page.evaluate(() => innerWidth))
})

test('主导航可进入产品内页', async ({ page }) => {
  await page.goto('/')
  if (test.info().project.name === 'mobile') await page.getByLabel('官网菜单').press('Enter')
  await page.getByRole('navigation').getByRole('link', { name: '产品能力' }).click()
  await expect(page).toHaveURL(/\/product$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('产品能力')
})

test('公开更新入口显示实际版本和下载链接', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('banner').getByRole('link', { name: '更新中心' }).click()
  await expect(page).toHaveURL(/\/updates$/)
  await expect(page.getByText('v2.4.0', { exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: '获取更新包' })).toHaveAttribute('href', '/downloads/dt.zip')
})

test('联系页预约表单提交到原线索接口', async ({ page }) => {
  await page.route('**/api/public/leads', (route) => route.fulfill({ json: { code: 200, data: {} } }))
  await page.goto('/contact')
  for (const region of [page.getByRole('main'), page.getByRole('contentinfo')]) {
    await expect(region.getByText('广州米姆信息科技有限公司')).toBeVisible()
    await expect(region.getByText('广州市天河区高普路38号405-415')).toBeVisible()
    await expect(region.getByRole('link', { name: '020-87581205' })).toHaveAttribute('href', 'tel:020-87581205')
    await expect(region.getByRole('link', { name: '14737363737' })).toHaveAttribute('href', 'tel:14737363737')
    await expect(region.getByRole('link', { name: 'sw@51miimu.com' })).toHaveAttribute('href', 'mailto:sw@51miimu.com')
  }
  await page.getByLabel('姓名').fill('演示访客')
  await page.getByLabel('联系电话').fill('13800000000')
  const request = page.waitForRequest((item) => item.url().endsWith('/api/public/leads') && item.method() === 'POST')
  await page.getByRole('button', { name: '预约专属演示' }).click()
  expect((await request).postDataJSON()).toMatchObject({ name: '演示访客', phone: '13800000000' })
  await expect(page.getByRole('status')).toContainText('提交成功')
})
