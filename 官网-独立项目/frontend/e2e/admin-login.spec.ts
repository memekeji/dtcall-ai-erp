import { expect, test } from 'playwright/test'

test('管理员可看到清晰的官网运营控制台登录入口', async ({ page }) => {
  await page.goto('/admin')

  await expect(page.getByRole('heading', { name: '官网运营控制台' })).toBeVisible()
  await expect(page.getByText('内容发布、线索跟进与站点治理', { exact: true })).toBeVisible()
  await expect(page.getByLabel('账号')).toBeVisible()
  await expect(page.getByLabel('密码')).toBeVisible()
  await expect(page.getByRole('button', { name: '进入工作台' })).toBeVisible()
})

test('运营驾驶舱按真实内容状态提供待办与治理入口', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  await page.route('**/api/admin/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname
    const data = adminFixture(pathname)
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data }) })
  })

  await page.goto('/admin')

  if (test.info().project.name === 'mobile') {
    await expect(page.getByLabel('切换后台页面')).toHaveValue('dashboard')
  } else {
    await expect(page.getByText('总览', { exact: true })).toBeVisible()
    await expect(page.getByText('内容管理', { exact: true })).toBeVisible()
    await expect(page.getByText('获客增长', { exact: true })).toBeVisible()
    await expect(page.getByText('系统设置', { exact: true })).toBeVisible()
  }
  await expect(page.getByRole('heading', { name: '官网经营总览' })).toBeVisible()
  await expect(page.getByText('已发布内容', { exact: true })).toBeVisible()
  await expect(page.getByText('草稿待发布', { exact: true })).toBeVisible()
  await expect(page.getByLabel('官网运营指标').getByText('待跟进线索', { exact: true })).toBeVisible()
  await expect(page.getByText('SEO 健康度', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: '待处理事项' })).toBeVisible()
  await expect(page.getByText('产品页：缺少描述', { exact: true })).toBeVisible()

  if (test.info().project.name === 'mobile') {
    const dashboardHeading = page.getByRole('heading', { name: '官网经营总览' })
    const bounds = await dashboardHeading.boundingBox()
    expect(bounds?.y).toBeLessThan(360)
  }
})

test('内容运营人员可筛选并新增新闻内容', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  await page.route('**/api/admin/**', async (route) => {
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: adminFixture(new URL(route.request().url()).pathname) }) })
  })

  await page.goto('/admin')
  await openAdminTab(page, '新闻动态', 'news')

  await expect(page.getByRole('heading', { name: '新闻动态' })).toBeVisible()
  await expect(page.getByRole('searchbox', { name: '搜索新闻动态' })).toBeVisible()
  await expect(page.getByRole('combobox', { name: '按状态筛选' })).toBeVisible()
  await page.getByRole('button', { name: '新增新闻动态' }).click()
  const editor = page.getByRole('dialog')
  await expect(editor).toBeVisible()
  await expect(page.locator('.editor-card')).toHaveCount(0)
  await editor.getByLabel('标题', { exact: true }).fill('系统升级通知')
  await editor.getByRole('button', { name: '应用修改' }).click()
  await expect(page.getByRole('row', { name: /系统升级通知.*草稿/ })).toBeVisible()
  await expect(page.getByRole('row', { name: /产品动态.*已发布/ })).toBeVisible()
})

test('咨询申请以官网表单来源和跟进动作为中心', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  await page.route('**/api/admin/**', async (route) => {
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: adminFixture(new URL(route.request().url()).pathname) }) })
  })

  await page.goto('/admin')
  await openAdminTab(page, '咨询申请', 'leads')

  const firstApplication = page.getByRole('row', { name: /王经理/ })
  await expect(page.getByRole('heading', { name: '官网咨询申请' })).toBeVisible()
  await expect(firstApplication.getByText('/contact', { exact: true })).toBeVisible()
  await firstApplication.getByRole('button', { name: '查看 / 跟进' }).click()
  const editor = page.getByRole('dialog')
  await expect(editor.getByText('来源页面', { exact: true })).toBeVisible()
  await expect(editor.getByText('官网表单申请', { exact: true })).toHaveCount(0)
  await expect(editor.getByRole('button', { name: '新增跟进' })).toBeVisible()
  await expect(page.getByRole('button', { name: '新增内容' })).toHaveCount(0)
})

test('SEO 体检可在线检查并显示最新检测结果', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  let completeAudit: (() => void) | undefined
  await page.route('**/api/admin/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname.endsWith('/seo/audit/run')) {
      await new Promise<void>((resolve) => { completeAudit = resolve })
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: '在线检测完成', data: [{ path: '/contact', message: '缺少页面描述', level: 'high' }] }) })
      return
    }
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: adminFixture(pathname) }) })
  })

  await page.goto('/admin')
  await openAdminTab(page, 'SEO 体检', 'seo')
  await page.getByRole('button', { name: '立即在线检测' }).click()
  await expect(page.getByRole('button', { name: '正在检测...' })).toBeDisabled()
  completeAudit?.()

  await expect(page.getByText('/contact：缺少页面描述', { exact: true })).toBeVisible()
  await expect(page.getByText(/最近在线检测：/)).toBeVisible()
})

test('版本先按表格浏览，取消编辑不修改列表', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  await page.route('**/api/admin/**', (route) => route.fulfill({ json: { code: 200, data: adminFixture(new URL(route.request().url()).pathname) } }))
  await page.goto('/admin')
  await openAdminTab(page, '版本发布', 'releases')
  const row = page.getByRole('row', { name: /DT 企业管理系统 1\.2\.3 稳定版.*草稿/ })
  await expect(row).toBeVisible()
  await expect(page.getByLabel('版本号', { exact: true })).toHaveCount(0)
  await row.getByRole('button', { name: '编辑' }).click()
  const editor = page.getByRole('dialog')
  await editor.getByLabel('标题', { exact: true }).fill('不应保存的标题')
  await editor.getByRole('button', { name: '取消' }).click()
  await expect(row).toBeVisible()
  await expect(page.getByText('不应保存的标题')).toHaveCount(0)
})

test('版本发布可上传并关联可下载的更新包', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  await page.route('**/api/admin/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname.endsWith('/releases/upload')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: { packageUrl: 'https://www.dtcall.cn/downloads/releases/dtcall-1.2.3.zip', packageName: 'dtcall-1.2.3.zip', checksum: 'a'.repeat(64), checksumType: 'sha256', packageSize: 2048, manifestUrl: 'https://www.dtcall.cn/api/public/updates/latest?channel=stable&platform=linux-docker-x64&releaseVersion=1.2.3' } }) })
      return
    }
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: adminFixture(pathname) }) })
  })

  await page.goto('/admin')
  await openAdminTab(page, '版本发布', 'releases')
  const row = page.getByRole('row', { name: /DT 企业管理系统 1\.2\.3 稳定版.*草稿/ })
  await row.getByRole('button', { name: '编辑' }).click()
  const editor = page.getByRole('dialog')
  await editor.getByLabel('选择更新包').setInputFiles({ name: 'dtcall-1.2.3.zip', mimeType: 'application/zip', buffer: Buffer.from('release package') })
  await editor.getByRole('button', { name: '上传并关联' }).click()

  await expect(editor.getByText('已生成 SHA-256 校验码', { exact: true })).toBeVisible()
  await expect(editor.getByLabel('更新包地址')).toHaveValue('https://www.dtcall.cn/downloads/releases/dtcall-1.2.3.zip')
  await expect(editor.getByLabel('更新包地址')).toHaveAttribute('readonly', '')
  await editor.locator('details > summary').click()
  await expect(editor.locator('input[value="2048"]')).toBeVisible()
  await editor.getByRole('button', { name: '应用修改' }).click()
  await expect(page.getByRole('row', { name: /dtcall-1\.2\.3\.zip.*草稿/ })).toBeVisible()
})

test('版本发布授权码可选择有效期、只显示一次并撤销', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  let selectedValidity = ''
  let revoked = false
  await page.route('**/api/admin/**', async (route) => {
    const request = route.request()
    const pathname = new URL(request.url()).pathname
    if (pathname === '/api/admin/release-authorizations' && request.method() === 'POST') {
      selectedValidity = request.postDataJSON().validity
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: { id: '31', code: 'dtpub_test-only-authorization-code', createdAt: '2026-11-28T00:00:00Z', expiresAt: '2026-11-29T00:00:00Z', createdBy: '发布管理员' } }) })
      return
    }
    if (pathname === '/api/admin/release-authorizations' && request.method() === 'GET') {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: [] }) })
      return
    }
    if (pathname === '/api/admin/release-authorizations/31' && request.method() === 'DELETE') {
      revoked = true
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: null }) })
      return
    }
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: adminFixture(pathname) }) })
  })

  await page.goto('/admin')
  await openAdminTab(page, '版本发布', 'releases')
  await page.getByRole('button', { name: '外部发布授权' }).click()
  await page.getByLabel('授权码有效期').selectOption('24h')
  await page.getByRole('button', { name: '生成授权码' }).click()

  await expect(page.getByLabel('官网发布授权码')).toHaveValue('dtpub_test-only-authorization-code')
  await expect(page.getByText(/授权码只显示一次/)).toBeVisible()
  expect(selectedValidity).toBe('24h')
  await page.getByRole('button', { name: '撤销授权码' }).click()
  await expect(page.getByRole('status')).toContainText('授权码已撤销')
  expect(revoked).toBe(true)
})

test('版本发布角色权限不足时显示调整方法', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  await page.route('**/api/admin/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === '/api/admin/release-authorizations') {
      await route.fulfill({ status: 403, contentType: 'application/json', body: JSON.stringify({ code: 403, message: '当前账号所属角色没有版本发布权限。请在“用户与角色”中为该角色添加 releases 权限，然后重新登录。', data: null }) })
      return
    }
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'ok', data: adminFixture(pathname) }) })
  })

  await page.goto('/admin')
  await openAdminTab(page, '版本发布', 'releases')
  await page.getByRole('button', { name: '外部发布授权' }).click()

  await expect(page.getByRole('alert')).toContainText('添加 releases 权限')
  await expect(page.getByRole('alert')).toContainText('重新登录')
})

test('角色权限通过勾选项编辑并保存', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'test-token'))
  let savedRoles: Array<{ name: string; permissions: string[] }> = []
  await page.route('**/api/admin/**', async (route) => {
    const request = route.request()
    const pathname = new URL(request.url()).pathname
    if (pathname === '/api/admin/roles' && request.method() === 'PUT') {
      savedRoles = request.postDataJSON()
      await route.fulfill({ json: { code: 200, data: savedRoles } })
      return
    }
    const data = pathname.endsWith('/roles')
      ? [{ id: 1, name: '内容运营', permissions: ['dashboard', 'content'], createdAt: '2026-11-28' }]
      : adminFixture(pathname)
    await route.fulfill({ json: { code: 200, data } })
  })

  await page.goto('/admin')
  await openAdminTab(page, '用户与角色', 'users')
  const row = page.getByRole('row', { name: /内容运营.*2/ })
  await row.getByRole('button', { name: '编辑' }).click()
  const editor = page.getByRole('dialog')
  const releasePermission = editor.getByLabel('版本发布', { exact: true })
  await expect(releasePermission).not.toBeChecked()
  await releasePermission.check()
  await editor.getByRole('button', { name: '应用修改' }).click()
  await expect(page.getByRole('row', { name: /内容运营.*3/ })).toBeVisible()
  await page.getByRole('button', { name: '保存用户与权限' }).click()
  await expect(page.getByRole('status')).toContainText('后台用户与角色已保存')
  expect(savedRoles[0].permissions).toContain('releases')
})

test('管理会话失效后自动返回登录页', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dt-site-admin-token', 'expired-token'))
  await page.route('**/api/admin/**', async (route) => {
    await route.fulfill({
      status: 401,
      contentType: 'application/json',
      body: JSON.stringify({ code: 401, message: '请先登录管理后台', data: null })
    })
  })

  await page.goto('/admin')

  await expect(page.getByRole('heading', { name: '官网运营控制台' })).toBeVisible()
  await expect(page.getByLabel('账号')).toBeVisible()
  await expect(page.getByRole('alert')).toHaveText('请先登录管理后台')
  await expect(page.evaluate(() => localStorage.getItem('dt-site-admin-token'))).resolves.toBeNull()
})

function adminFixture(pathname: string): unknown {
  if (pathname.endsWith('/dashboard')) return { pageCount: 2, productCount: 1, solutionCount: 1, caseCount: 0, newsCount: 1, releaseCount: 1, leadCount: 2, seoScore: 82 }
  if (pathname.endsWith('/site')) return { name: 'DT', subtitle: '', slogan: '', description: '', logo: 'DT', domain: '', phone: '', email: '', address: '', icp: '', seo: {} }
  if (pathname.endsWith('/pages')) return [{ id: 1, title: '首页', slug: 'home', summary: '', path: '/', status: 'published', updatedAt: '2026-07-29', seo: { title: '首页', description: '首页描述', canonical: '/' }, blocks: [] }, { id: 2, title: '产品页', slug: 'product', summary: '', path: '/product', status: 'draft', updatedAt: '2026-07-29', seo: { title: '产品', description: '', canonical: '' }, blocks: [] }]
  if (pathname.endsWith('/products')) return [{ id: 3, title: 'CRM', slug: 'crm', summary: '', icon: '', tags: [], highlights: [], detail: '', status: 'published', order: 1, updatedAt: '2026-07-29', seo: { title: 'CRM', description: '产品描述', canonical: '/product' } }]
  if (pathname.endsWith('/solutions')) return [{ id: 4, title: '销售解决方案', slug: 'sales', summary: '', category: '销售', cover: '', tags: [], body: '', status: 'draft', order: 1, updatedAt: '2026-07-29', seo: {} }]
  if (pathname.endsWith('/news')) return [{ id: 5, title: '产品动态', slug: 'news', summary: '', category: '动态', cover: '', tags: [], body: '', status: 'published', order: 1, updatedAt: '2026-07-29', seo: {} }]
  if (pathname.endsWith('/leads')) return [{ id: 1, name: '王经理', company: '示例公司', phone: '13800000000', email: 'wang@example.com', demandType: '申请试用', message: '希望预约产品演示', status: 'new', sourcePath: '/contact', createdAt: '2026-07-29 10:00', followups: [] }, { id: 2, name: '李经理', company: '客户公司', phone: '13900000000', message: '询价', status: 'closed', sourcePath: '/product', createdAt: '2026-07-28 10:00' }]
  if (pathname.endsWith('/seo/audit')) return [{ path: '产品页', message: '缺少描述', level: 'warning' }]
  if (pathname.endsWith('/resources')) return { resources: [], faqs: [] }
  if (pathname.endsWith('/releases')) return [{ id: 6, version: '1.2.3', title: 'DT 企业管理系统 1.2.3 稳定版', summary: '版本说明', packageUrl: '', checksum: '', checksumType: 'sha256', target: 'Linux Docker', channel: 'stable', platform: 'linux-docker-x64', build: '20260729.1', packageSize: 0, status: 'draft', publishedAt: '2026-07-29', updatedAt: '2026-07-29', highlights: [] }]
  if (pathname.endsWith('/logs')) return [{ id: 1, user: '管理员', action: '发布新闻', targetType: 'news', targetId: 5, ip: '127.0.0.1', createdAt: '2026-07-29 12:00' }]
  return []
}

async function openAdminTab(page: import('playwright/test').Page, label: string, value: string) {
  if (test.info().project.name === 'mobile') {
    await page.getByLabel('切换后台页面').selectOption(value)
  } else {
    await page.getByRole('button', { name: label, exact: true }).click()
  }
}
