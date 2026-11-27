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
  const inlineShot = page.getByRole('img', { name: '企业网盘产品界面（演示数据）' })
  await expect(page.getByRole('navigation', { name: '工作台章节' })).toHaveCount(0)
  if (!desktop) {
    await expect(opening).toHaveCSS('transform', 'none')
    await expect(stage.locator('.story-screens')).toBeHidden()
    await expect(inlineShot).toBeVisible()
  } else {
    await expect(stage).toHaveCSS('position', 'sticky')
    await expect(stage).toHaveAttribute('data-active', '0')
    await page.getByRole('heading', { name: '资料协同中心' }).evaluate(element => element.scrollIntoView({ block: 'center', behavior: 'instant' }))
    await expect(stage).toHaveAttribute('data-active', '1')
    await expect(stage.locator('.story-progress')).toHaveCSS('opacity', '1')
    await page.getByRole('heading', { name: '交付进度总览' }).evaluate(element => element.scrollIntoView({ block: 'center', behavior: 'instant' }))
    await expect(stage).toHaveAttribute('data-active', '2')
    await page.getByRole('heading', { name: '管理层看板' }).evaluate(element => element.scrollIntoView({ block: 'center', behavior: 'instant' }))
    await expect(stage).toHaveAttribute('data-active', '0')
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await expect(stage.locator('.story-screens')).toBeHidden()
    await expect(inlineShot).toBeVisible()
  }
  await inlineShot.scrollIntoViewIfNeeded()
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

test('五个内容页按各自用途呈现详情与转化信息', async ({ page }) => {
  await page.route('**/api/public/pages/**', (route) => {
    const path = new URL(route.request().url()).pathname
    const key = path.split('/').pop() || ''
    const titles: Record<string, string> = { product: '产品能力', solutions: '解决方案', cases: '客户案例', news: '新闻动态', resources: '帮助资源' }
    return route.fulfill({ json: { code: 200, data: { title: titles[key], blocks: [{ id: 1, title: titles[key], subtitle: `${titles[key]}：面向客户的专业说明`, content: '从业务现状出发，建立可执行、可追踪的管理路径。', visible: true }] } } })
  })
  await page.route('**/api/public/products', (route) => route.fulfill({ json: { code: 200, data: [{ id: 1, title: '客户与销售 CRM', slug: 'crm', summary: '管理线索、客户与商机', description: '建立从客户接触到销售回款的统一管理闭环。', features: ['客户公海', '商机阶段', '跟进提醒'], metrics: [{ label: '数据口径', value: '统一' }], status: 'published' }] } }))
  await page.route('**/api/public/solutions', (route) => route.fulfill({ json: { code: 200, data: [{ id: 2, title: '制造企业数字化管理方案', category: '制造业', slug: 'manufacturing', summary: '串联订单、生产、质检和交付。', content: '制造业务常见难点是订单状态分散。方案以订单为主线，连接生产排期、质量节点和合同回款。', tags: ['订单协同', '生产计划', '质量追踪'], status: 'published' }] } }))
  await page.route('**/api/public/cases', (route) => route.fulfill({ json: { code: 200, data: [{ id: 3, title: '某装备企业订单交付协同实践', category: '装备制造', slug: 'equipment', summary: '统一订单、生产任务和交付节点视图。', content: '实践背景：业务使用多份表格同步订单。落地内容：关联客户订单、合同回款与项目节点。', tags: ['业务背景', '落地实践'], publishedAt: '2026-11-20', status: 'published' }] } }))
  await page.route('**/api/public/news', (route) => route.fulfill({ json: { code: 200, data: [{ id: 4, title: 'AI 工作流与知识库能力更新', category: '产品更新', slug: 'ai-workflow', summary: '完善业务意图识别与知识库问答。', content: '本次更新聚焦企业知识检索与流程辅助，帮助员工在业务处理过程中快速查找相关信息。', tags: ['AI 工作流'], publishedAt: '2026-11-21', status: 'published' }] } }))
  await page.route('**/api/public/resources', (route) => route.fulfill({ json: { code: 200, data: { resources: [{ id: 5, title: '企业管理系统选型白皮书', category: '白皮书', summary: '从流程、权限、部署与扩展性评估产品选型。', fileUrl: '', needLead: true, tags: ['系统选型', '部署'], status: 'published' }], faqs: [{ id: 6, question: '如何评估部署方式？', answer: '可结合数据安全、网络环境和运维能力评估。', category: '部署', status: 'published' }] } } }))

  const pages = [
    { path: '/product', title: '产品能力', text: '建立从客户接触到销售回款的统一管理闭环。', section: '核心功能' },
    { path: '/solutions', title: '解决方案', text: '方案以订单为主线，连接生产排期、质量节点和合同回款。', section: '方案路径' },
    { path: '/cases', title: '客户案例', text: '实践背景：业务使用多份表格同步订单。', section: '实践背景' },
    { path: '/news', title: '新闻动态', text: '本次更新聚焦企业知识检索与流程辅助', section: '发布日期' },
    { path: '/resources', title: '帮助资源', text: '产品选型', section: '获取资料' }
  ]

  for (const item of pages) {
    await page.goto(item.path)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(item.title)
    await expect(page.getByText(item.text, { exact: false })).toBeVisible()
    await expect(page.getByText(item.section, { exact: false }).first()).toBeVisible()
  }
  await page.goto('/product')
  await expect(page.getByTestId('product-screenshot')).toHaveAttribute('src', '/product-shots/customer-crm.png')
  await page.goto('/resources')
  await expect(page.getByRole('link', { name: '咨询获取资料' })).toHaveAttribute('href', '/contact')
  await expect(page.getByText('如何评估部署方式？')).toBeVisible()
})

test('产品八个模块均展示对应界面截图并可浏览模块图集', async ({ page }) => {
  const products = [
    ['crm', '客户与销售 CRM', ['customer-crm.png', 'customer-orders.png']],
    ['contract-finance', '合同与财务协同', ['contract-list.png', 'finance-center.png', 'invoice-list.png']],
    ['production-project', '生产与项目交付', ['production-dashboard.png', 'project-progress.png']],
    ['ai-workflow', 'AI 工作流与知识库', ['ai-workflow-list.png', 'ai-knowledge-base.png']],
    ['oa-collaboration', 'OA 审批与组织协同', ['approval-center.png', 'approval-flows.png']],
    ['enterprise-drive', '企业网盘与文档中心', ['drive-workspace.png', 'disk-personal.png']],
    ['business-dashboard', '经营数据看板', ['business-dashboard.png', 'operations-overview.png']],
    ['security-deployment', '权限安全与私有化部署', ['role-management.png']]
  ] as const
  await page.route('**/api/public/products', (route) => route.fulfill({ json: { code: 200, data: products.map(([slug, title], index) => ({ id: index + 1, slug, title, summary: `${title}覆盖实际业务流程`, description: `${title}将相关业务数据与操作流程集中呈现，支持企业日常管理和持续协作。`, features: ['业务数据查看', '流程协同处理', '过程状态追踪', '权限与记录管理'], sort: index + 1, status: 'published' })) } }))
  await page.goto('/product')
  const entries = page.locator('.entry-product')
  await expect(entries).toHaveCount(8)
  for (const [slug, title, images] of products) {
    const entry = page.locator(`#module-${slug}`)
    await expect(entry.getByRole('heading', { level: 2, name: title })).toBeAttached()
    await expect(entry.locator('.module-feature-list li')).toHaveCount(4)
    const current = entry.getByTestId('product-screenshot')
    const controls = entry.getByRole('group', { name: `${title}界面图集` }).getByRole('button')
    await expect(controls).toHaveCount(images.length > 1 ? images.length : 0)
    for (const [index, filename] of images.entries()) {
      if (index > 0) {
        await controls.nth(index).press('Enter')
        await expect(controls.nth(index)).toHaveAttribute('aria-pressed', 'true')
      }
      await current.scrollIntoViewIfNeeded()
      await expect(current).toHaveAttribute('src', `/product-shots/${filename}`)
      await expect(entry.getByRole('link', { name: /原图$/ })).toHaveAttribute('href', `/product-shots/${filename}`)
      await expect(current).toHaveJSProperty('naturalWidth', 1360)
    }
  }
})

test('方案、案例、新闻与资料页展示相关真实界面配图', async ({ page }) => {
  await page.route('**/api/public/pages/**', (route) => {
    const slug = new URL(route.request().url()).pathname.split('/').pop() || ''
    const title = ({ solutions: '解决方案', cases: '客户案例', news: '新闻动态', resources: '帮助资源' } as Record<string, string>)[slug] || slug
    return route.fulfill({ json: { code: 200, data: { title, blocks: [] } } })
  })
  await page.route('**/api/public/solutions', (route) => route.fulfill({ json: { code: 200, data: [
    { id: 1, title: '制造企业全流程数字化管理方案', category: '制造业', slug: 'manufacturing-digital-management', summary: '串联订单、生产、质检与交付', content: '从客户订单和合同开始，连接生产任务、质量节点与交付进度，形成可追踪的业务协作路径。', tags: ['订单协同', '生产计划'], status: 'published' },
    { id: 2, title: '销售型企业增长管理方案', category: '销售型企业', slug: 'sales-growth-management', summary: '统一线索、商机与回款信息', content: '围绕线索分配、客户跟进、商机阶段与合同回款建立持续可见的销售管理流程。', tags: ['CRM', '合同回款'], status: 'published' },
    { id: 6, title: '新发布的业务方案', slug: 'new-solution', summary: '此方案尚无核验配图。', tags: [], status: 'published' }
  ] } }))
  await page.route('**/api/public/cases', (route) => route.fulfill({ json: { code: 200, data: [{ id: 3, title: '装备制造企业订单交付实践', category: '装备制造', slug: 'equipment-manufacturing-case', summary: '连接客户订单、生产任务和交付节点', content: '通过统一展示销售订单、合同回款、生产任务和交付节点，帮助管理团队查看业务状态。', tags: ['生产管理', '交付'], status: 'published' }] } }))
  await page.route('**/api/public/news', (route) => route.fulfill({ json: { code: 200, data: [{ id: 4, title: 'AI 工作流能力更新', category: '产品更新', slug: 'ai-workflow-upgrade', summary: '完善知识问答和流程辅助', content: '更新聚焦知识检索与流程辅助场景，帮助员工在业务处理过程中查找相关信息。', tags: ['AI 工作流'], publishedAt: '2026-11-26', status: 'published' }] } }))
  await page.route('**/api/public/resources', (route) => route.fulfill({ json: { code: 200, data: { resources: [{ id: 5, title: 'DT 企业智能管理系统功能手册', category: '产品手册', slug: 'product-manual', summary: '了解 CRM、合同财务、生产项目、OA、AI 和企业网盘的产品能力。', fileUrl: '', needLead: false, tags: ['产品手册'], status: 'published' }], faqs: [] } } }))

  await page.goto('/solutions')
  const unmapped = page.locator('article').filter({ has: page.getByRole('heading', { name: '新发布的业务方案' }) })
  await expect(unmapped).toBeVisible()
  await expect(unmapped.locator('img')).toHaveCount(0)

  for (const path of ['/solutions', '/cases', '/news', '/resources']) {
    await page.goto(path)
    const images = page.locator('.content-visual img')
    await expect(images.first()).toBeAttached()
    for (const image of await images.all()) {
      await image.scrollIntoViewIfNeeded()
      await expect(image).not.toHaveJSProperty('naturalWidth', 0)
    }
  }
})

test('产品与客户场景采用宽幅真实界面，而非卡片尾部小图', async ({ page }) => {
  await page.route('**/api/public/products', (route) => route.fulfill({ json: { code: 200, data: [
    { id: 1, slug: 'crm', title: '客户与销售 CRM', summary: '线索、客户与商机协同', description: '连接从首次接触到回款的客户管理过程。', features: ['客户公海', '商机阶段', '跟进提醒'], sort: 1, status: 'published' },
    { id: 2, slug: 'contract-finance', title: '合同与财务协同', summary: '合同履约与经营收支关联', description: '将合同、发票和回款纳入一致的经营流程。', features: ['合同全周期', '回款计划', '费用审批'], sort: 2, status: 'published' }
  ] } }))
  await page.goto('/product')
  const module = page.locator('#module-crm')
  await expect(module.locator('.content-visual')).toBeAttached()
  const dimensions = await module.locator('[data-testid="product-screenshot"]').evaluate((image: HTMLImageElement) => {
    const frame = image.closest('.content-visual')!.getBoundingClientRect()
    const article = image.closest('.content-entry')!.getBoundingClientRect()
    return { imageRatio: frame.width / article.width, imageVisible: frame.width > 0 && image.currentSrc.endsWith('/customer-crm.png') }
  })
  expect(dimensions.imageRatio).toBeGreaterThan(0.55)
  expect(dimensions.imageVisible).toBeTruthy()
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
