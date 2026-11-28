import { FormEvent, useEffect, useState } from 'react'
import type { AdminUser, BackupInfo, ContentItem, DashboardStats, FAQ, Lead, NavigationItem, OperationLog, Page, PageBlock, Product, PublicResources, Release, ReleaseAuthorization, ReleaseAuthorizationIssue, Resource, Role, SEO, SEOAudit, SiteConfig } from './api'
import { api } from './api'

type AdminTab = 'dashboard' | 'site' | 'navigation' | 'pages' | 'products' | 'solutions' | 'cases' | 'news' | 'resources' | 'releases' | 'leads' | 'seo' | 'users' | 'logs' | 'backups'
type AdminNavGroup = '总览' | '内容管理' | '获客增长' | '系统设置'

type AdminData = {
  dashboard: DashboardStats | null
  site: SiteConfig | null
  navigation: NavigationItem[]
  pages: Page[]
  products: Product[]
  solutions: ContentItem[]
  cases: ContentItem[]
  news: ContentItem[]
  resources: PublicResources | null
  releases: Release[]
  leads: Lead[]
  audit: SEOAudit | null
  users: AdminUser[]
  roles: Role[]
  logs: OperationLog[]
  backups: BackupInfo[]
}

const tabs: Array<{ key: AdminTab; label: string; desc: string; group: AdminNavGroup }> = [
  { key: 'dashboard', label: '经营总览', desc: '查看官网运营状态、待办事项和近期动态', group: '总览' },
  { key: 'pages', label: '页面内容', desc: '维护页面结构、路径与搜索优化', group: '内容管理' },
  { key: 'navigation', label: '导航管理', desc: '维护顶部与页脚导航入口', group: '内容管理' },
  { key: 'products', label: '产品能力', desc: '管理产品能力、亮点与展示顺序', group: '内容管理' },
  { key: 'solutions', label: '解决方案', desc: '管理行业和场景解决方案内容', group: '内容管理' },
  { key: 'cases', label: '客户案例', desc: '管理案例、成果和行业标签', group: '内容管理' },
  { key: 'news', label: '新闻动态', desc: '管理产品动态和内容文章', group: '内容管理' },
  { key: 'resources', label: '资源与 FAQ', desc: '管理资料下载与常见问题', group: '内容管理' },
  { key: 'releases', label: '版本发布', desc: '管理部署包、更新说明与版本渠道', group: '内容管理' },
  { key: 'leads', label: '咨询申请', desc: '处理官网表单提交的试用、演示与咨询申请', group: '获客增长' },
  { key: 'seo', label: 'SEO 体检', desc: '检查页面覆盖与待优化项', group: '获客增长' },
  { key: 'site', label: '站点配置', desc: '维护官网标识、联系信息与全站 SEO', group: '系统设置' },
  { key: 'users', label: '用户与角色', desc: '管理后台登录用户和权限', group: '系统设置' },
  { key: 'logs', label: '操作日志', desc: '查看后台变更历史', group: '系统设置' },
  { key: 'backups', label: '数据备份', desc: '创建与查看网站数据备份', group: '系统设置' }
]

const navGroups: AdminNavGroup[] = ['总览', '内容管理', '获客增长', '系统设置']

const initialData: AdminData = {
  dashboard: null,
  site: null,
  navigation: [],
  pages: [],
  products: [],
  solutions: [],
  cases: [],
  news: [],
  resources: null,
  releases: [],
  leads: [],
  audit: null,
  users: [],
  roles: [],
  logs: [],
  backups: []
}

export function AdminApp() {
  const [logged, setLogged] = useState(Boolean(localStorage.getItem('dt-site-admin-token')))
  const [loginForm, setLoginForm] = useState({ username: 'admin', password: '' })
  const [tab, setTab] = useState<AdminTab>('dashboard')
  const [data, setData] = useState<AdminData>(initialData)
  const [loading, setLoading] = useState(false)
  const [seoAuditing, setSEOAuditing] = useState(false)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const handleAuthExpired = (event: Event) => {
      const message = (event as CustomEvent<string>).detail || '登录状态已失效，请重新登录。'
      setData(initialData)
      setLogged(false)
      setNotice(message)
    }
    window.addEventListener('dt-site-admin-auth-expired', handleAuthExpired)
    return () => window.removeEventListener('dt-site-admin-auth-expired', handleAuthExpired)
  }, [])

  useEffect(() => {
    if (!logged) return
    void loadAll()
  }, [logged])

  async function loadAll(announce = false) {
    setLoading(true)
    try {
      const [dashboard, site, navigation, pages, products, solutions, cases, news, resources, releases, leads, audit, users, roles, logs, backups] = await Promise.all([
        api.admin.dashboard(), api.admin.site(), api.admin.navigation(), api.admin.pages(), api.admin.products(), api.admin.solutions(), api.admin.cases(), api.admin.news(), api.admin.resources(), api.admin.releases(), api.admin.leads(), api.admin.seoAudit(), api.admin.users(), api.admin.roles(), api.admin.logs(), api.admin.backups()
      ])
      setData({ dashboard, site, navigation, pages, products, solutions, cases, news, resources, releases, leads, audit, users, roles, logs, backups })
      setNotice(announce ? '数据已同步' : '')
    } catch (error) {
      setNotice(error instanceof Error ? error.message : '后台数据加载失败')
    } finally {
      setLoading(false)
    }
  }

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      const result = await api.admin.login(loginForm.username, loginForm.password)
      localStorage.setItem('dt-site-admin-token', result.token)
      setLogged(true)
      setNotice(`欢迎回来，${result.user.displayName}`)
    } catch (error) {
      setNotice(error instanceof Error ? error.message : '登录失败')
    }
  }

  async function logout() {
    try {
      await api.admin.logout()
    } finally {
      localStorage.removeItem('dt-site-admin-token')
      setLogged(false)
      setData(initialData)
    }
  }

  async function saveCurrent() {
    setLoading(true)
    try {
      if (tab === 'site' && data.site) await api.admin.updateSite(data.site)
      if (tab === 'navigation') await api.admin.updateNavigation(data.navigation)
      if (tab === 'pages') await api.admin.updatePages(data.pages)
      if (tab === 'products') await api.admin.updateProducts(data.products)
      if (tab === 'solutions') await api.admin.updateSolutions(data.solutions)
      if (tab === 'cases') await api.admin.updateCases(data.cases)
      if (tab === 'news') await api.admin.updateNews(data.news)
      if (tab === 'resources' && data.resources) await api.admin.updateResources(data.resources)
      if (tab === 'releases') await api.admin.saveReleases(data.releases)
      if (tab === 'leads') await api.admin.updateLeads(data.leads)
      if (tab === 'users') {
        await api.admin.updateUsers(data.users)
        await api.admin.updateRoles(data.roles)
      }
      await loadAll()
      setNotice(tab === 'releases' ? '保存成功，DT 企业管理系统版本发布已更新' : '保存成功，后台配置已发布到官网')
    } catch (error) {
      setNotice(error instanceof Error ? error.message : '保存失败')
    } finally {
      setLoading(false)
    }
  }

  async function createBackup() {
    setLoading(true)
    try {
      await api.admin.createBackup()
      const backups = await api.admin.backups()
      setData((value) => ({ ...value, backups }))
      setNotice('备份创建成功')
    } catch (error) {
      setNotice(error instanceof Error ? error.message : '备份失败')
    } finally {
      setLoading(false)
    }
  }

  if (!logged) {
    return (
      <main className="admin-login-page">
        <section className="admin-login-brand" aria-hidden="true">
          <div className="admin-login-mark">DT</div>
          <span className="admin-login-kicker">Official Site Operations</span>
          <h1>让官网运营<br />更清晰、更可控。</h1>
          <p>将内容发布、线索跟进、搜索优化与版本发布集中在一个连续的运营工作台。</p>
          <div className="admin-login-points">
            <span>内容治理</span><span>获客跟进</span><span>站点发布</span>
          </div>
        </section>
        <section className="login-card">
          <div className="login-card-heading">
            <span className="eyebrow">DT OFFICIAL SITE</span>
            <h2>官网运营控制台</h2>
            <p>内容发布、线索跟进与站点治理</p>
          </div>
          <form onSubmit={login}>
            <label>账号<input value={loginForm.username} onChange={(event) => setLoginForm({ ...loginForm, username: event.target.value })} autoComplete="username" /></label>
            <label>密码<input type="password" value={loginForm.password} onChange={(event) => setLoginForm({ ...loginForm, password: event.target.value })} placeholder="请输入后台密码" autoComplete="current-password" /></label>
            <button className="primary-action" disabled={loading}>进入工作台</button>
          </form>
          {notice ? <p className="form-message" role="alert">{notice}</p> : null}
        </section>
      </main>
    )
  }

  async function runSEOAudit() {
    setSEOAuditing(true)
    try {
      const audit = await api.admin.runSEOAudit()
      setData((value) => ({ ...value, audit }))
      setNotice(`在线检测完成，发现 ${audit.issues.length} 项待优化内容`)
    } catch (error) {
      setNotice(error instanceof Error ? error.message : '在线检测失败')
    } finally {
      setSEOAuditing(false)
    }
  }

  const currentTab = tabs.find((item) => item.key === tab)

  return (
    <main className="admin-shell">
      <aside className="admin-sidebar">
        <div className="admin-sidebar-brand">
          <span className="admin-brand-mark">DT</span>
          <div><strong>官网运营</strong><span>Official Site Console</span></div>
        </div>
        <nav>
          {navGroups.map((group) => <div className="admin-nav-group" key={group}>
            <span className="admin-nav-group-title">{group}</span>
            {tabs.filter((item) => item.group === group).map((item) => (
              <button className={tab === item.key ? 'active' : ''} key={item.key} onClick={() => setTab(item.key)}><span>{item.label}</span></button>
            ))}
          </div>)}
        </nav>
      </aside>
      <section className="admin-workspace">
        <header className="admin-topbar">
          <div>
            <span className="eyebrow">{currentTab?.group} / {currentTab?.label}</span>
            <h1>{tab === 'dashboard' ? '官网经营总览' : currentTab?.label}</h1>
            <p>{currentTab?.desc}</p>
          </div>
          <div className="admin-actions">
            <button className="secondary-action" onClick={() => void loadAll(true)} disabled={loading}>刷新</button>
            {isSaveable(tab) ? <button className="primary-action" onClick={saveCurrent} disabled={loading}>保存并发布</button> : null}
            <button className="ghost-action" onClick={logout}>退出</button>
          </div>
        </header>
        {notice ? <div className="admin-notice">{notice}</div> : null}
        {renderPanel(tab, data, setData, createBackup, setTab, runSEOAudit, seoAuditing)}
      </section>
    </main>
  )
}

function renderPanel(tab: AdminTab, data: AdminData, setData: (next: AdminData | ((value: AdminData) => AdminData)) => void, createBackup: () => void, navigate: (tab: AdminTab) => void, runSEOAudit: () => void, seoAuditing: boolean) {
  if (tab === 'dashboard') return <DashboardPanel data={data} navigate={navigate} />
  if (tab === 'site' && data.site) return <SitePanel site={data.site} update={(site) => setData((value) => ({ ...value, site }))} />
  if (tab === 'navigation') return <NavigationPanel items={data.navigation} update={(navigation) => setData((value) => ({ ...value, navigation }))} />
  if (tab === 'pages') return <PagePanel items={data.pages} update={(pages) => setData((value) => ({ ...value, pages }))} />
  if (tab === 'products') return <ProductPanel items={data.products} update={(products) => setData((value) => ({ ...value, products }))} />
  if (tab === 'solutions') return <ContentPanel title="解决方案" type="solution" items={data.solutions} update={(solutions) => setData((value) => ({ ...value, solutions }))} />
  if (tab === 'cases') return <ContentPanel title="客户案例" type="case" items={data.cases} update={(cases) => setData((value) => ({ ...value, cases }))} />
  if (tab === 'news') return <ContentPanel title="新闻动态" type="news" items={data.news} update={(news) => setData((value) => ({ ...value, news }))} />
  if (tab === 'resources' && data.resources) return <ResourcesPanel data={data.resources} update={(resources) => setData((value) => ({ ...value, resources }))} />
  if (tab === 'releases') return <ReleasePanel items={data.releases} update={(releases) => setData((value) => ({ ...value, releases }))} />
  if (tab === 'leads') return <LeadPanel items={data.leads} update={(leads) => setData((value) => ({ ...value, leads }))} />
  if (tab === 'seo') return <SEOPanel audit={data.audit} pages={data.pages} products={data.products} runAudit={runSEOAudit} auditing={seoAuditing} />
  if (tab === 'users') return <UsersPanel users={data.users} roles={data.roles} updateUsers={(users) => setData((value) => ({ ...value, users }))} updateRoles={(roles) => setData((value) => ({ ...value, roles }))} />
  if (tab === 'logs') return <LogsPanel items={data.logs} />
  if (tab === 'backups') return <BackupsPanel items={data.backups} createBackup={createBackup} />
  return <div className="admin-card">数据加载中</div>
}

function DashboardPanel({ data, navigate }: { data: AdminData; navigate: (tab: AdminTab) => void }) {
  const contentItems = [...data.pages, ...data.products, ...data.solutions, ...data.cases, ...data.news, ...(data.resources?.resources || []), ...data.releases]
  const publishedCount = contentItems.filter((item) => item.status === 'published').length
  const draftCount = contentItems.filter((item) => item.status === 'draft').length
  const openLeads = data.leads.filter((item) => !['closed', 'lost', 'invalid'].includes(item.status || 'new'))
  const seoIssues = data.audit?.issues || []
  const cards = [
    { label: '已发布内容', value: publishedCount, note: '可在官网公开访问' },
    { label: '草稿待发布', value: draftCount, note: '需要确认后发布' },
    { label: '待跟进线索', value: openLeads.length, note: '仍在转化流程中' },
    { label: 'SEO 健康度', value: `${data.audit?.score || 0}%`, note: seoIssues.length ? `${seoIssues.length} 项需要优化` : '当前没有严重问题' }
  ]
  const actions = [
    ...seoIssues.map((text) => ({ label: text, tag: 'SEO 风险', tab: 'seo' as AdminTab })),
    ...(draftCount ? [{ label: `${draftCount} 项内容仍处于草稿状态`, tag: '待发布', tab: 'pages' as AdminTab }] : []),
    ...(openLeads.length ? [{ label: `${openLeads.length} 条线索等待跟进`, tag: '获客', tab: 'leads' as AdminTab }] : [])
  ]
  return (
    <div className="admin-dashboard">
      <section className="admin-metric-grid" aria-label="官网运营指标">
        {cards.map((card) => <div className="admin-metric-card" key={card.label}><span>{card.label}</span><strong>{card.value}</strong><small>{card.note}</small></div>)}
      </section>
      <section className="admin-dashboard-grid">
        <div className="admin-panel admin-actions-panel"><div className="admin-panel-heading"><div><span>OPERATION QUEUE</span><h2>待处理事项</h2></div><button className="text-action" type="button" onClick={() => navigate('seo')}>查看 SEO</button></div>{actions.length ? <div className="admin-action-list">{actions.map((action) => <button type="button" key={`${action.tag}-${action.label}`} onClick={() => navigate(action.tab)}><span className="status-chip warning">{action.tag}</span><strong>{action.label}</strong><b>›</b></button>)}</div> : <EmptyState text="当前没有需要立即处理的事项。" />}</div>
        <div className="admin-panel"><div className="admin-panel-heading"><div><span>LEAD PIPELINE</span><h2>待跟进线索</h2></div><button className="text-action" type="button" onClick={() => navigate('leads')}>全部线索</button></div>{openLeads.length ? <div className="admin-lead-list">{openLeads.slice(0, 5).map((lead) => <button type="button" key={lead.id} onClick={() => navigate('leads')}><span className="lead-avatar">{lead.name.slice(0, 1)}</span><span><strong>{lead.name}</strong><small>{lead.company || lead.demandType || '官网咨询'}</small></span><em>{lead.status || 'new'}</em></button>)}</div> : <EmptyState text="暂无待跟进线索，新的官网咨询会自动出现在这里。" />}</div>
        <div className="admin-panel admin-activity-panel"><div className="admin-panel-heading"><div><span>RECENT ACTIVITY</span><h2>最近操作</h2></div><button className="text-action" type="button" onClick={() => navigate('logs')}>查看日志</button></div>{data.logs.length ? <div className="admin-activity-list">{data.logs.slice(0, 5).map((log) => <div key={log.id}><span></span><p><strong>{log.user}</strong>{log.action}<small>{log.createdAt}</small></p></div>)}</div> : <EmptyState text="暂无操作记录。" />}</div>
      </section>
    </div>
  )
}

function SitePanel({ site, update }: { site: SiteConfig; update: (site: SiteConfig) => void }) {
  return <PanelIntro title="站点配置" text="这里是官网所有公开联系方式的统一来源，前台电话、邮箱、地址、页脚和联系区都会读取这些配置。"><div className="admin-form-grid">
    {field('站点名称', site.name, (name) => update({ ...site, name }))}
    {field('LOGO 文案', site.logo, (logo) => update({ ...site, logo }))}
    {field('副标题', site.subtitle, (subtitle) => update({ ...site, subtitle }))}
    {field('主标语', site.slogan, (slogan) => update({ ...site, slogan }))}
    {readonlyField('官网域名', 'https://www.dtcall.cn')}
    {field('运营公司', site.company, (company) => update({ ...site, company }))}
    {field('联系电话（多个号码用 / 分隔）', site.phone, (phone) => update({ ...site, phone }))}
    {field('联系邮箱', site.email, (email) => update({ ...site, email }))}
    {field('地址', site.address, (address) => update({ ...site, address }))}
    {field('ICP备案', site.icp, (icp) => update({ ...site, icp }))}
    {field('主题色', site.themePrimary || '', (themePrimary) => update({ ...site, themePrimary }))}
    {textareaField('站点描述', site.description, (description) => update({ ...site, description }))}
    <SEOEditor seo={site.seo} update={(seo) => update({ ...site, seo })} />
  </div></PanelIntro>
}

function NavigationPanel({ items, update }: { items: NavigationItem[]; update: (items: NavigationItem[]) => void }) {
  return <EditableList items={items} update={update} emptyText="暂无导航，点击新增创建顶部或页脚导航。" create={() => ({ id: Date.now(), label: '新导航', path: '/', order: items.length + 1, visible: true, position: 'header', target: '_self' })} render={(item, index, setItem) => <>
    {field('名称', item.label, (label) => setItem({ ...item, label }))}
    {field('路径', item.path, (path) => setItem({ ...item, path }))}
    {selectField('位置', item.position || 'header', ['header', 'footer'], (position) => setItem({ ...item, position }))}
    {selectField('打开方式', item.target || '_self', ['_self', '_blank'], (target) => setItem({ ...item, target }))}
    {numberField('排序', item.order, (order) => setItem({ ...item, order }))}
    {switchField('显示', item.visible, (visible) => setItem({ ...item, visible }))}
  </>} />
}

function PagePanel({ items, update }: { items: Page[]; update: (items: Page[]) => void }) {
  return <EditableList items={items} update={update} emptyText="暂无页面，点击新增创建独立页面。" create={() => ({ id: Date.now(), slug: 'new-page', title: '新页面', summary: '', path: '/new-page', seo: emptySEO(), blocks: [newPageBlock()], status: 'draft', updatedAt: new Date().toISOString() })} render={(item, index, setItem) => <>
    {field('页面标题', item.title, (title) => setItem({ ...item, title }))}
    {field('页面标识', item.slug, (slug) => setItem({ ...item, slug }))}
    {field('独立页面路径', item.path, (path) => setItem({ ...item, path }))}
    {selectField('状态', item.status, ['published', 'draft', 'hidden'], (status) => setItem({ ...item, status }))}
    {textareaField('摘要', item.summary, (summary) => setItem({ ...item, summary }))}
    <PageBlockEditor blocks={item.blocks || []} update={(blocks) => setItem({ ...item, blocks })} />
    <SEOEditor seo={item.seo} update={(seo) => setItem({ ...item, seo })} />
  </>} />
}

function ProductPanel({ items, update }: { items: Product[]; update: (items: Product[]) => void }) {
  return <EditableList items={items} update={update} emptyText="暂无产品能力，点击新增创建首页产品卡片。" create={() => ({ id: Date.now(), slug: 'new-product', title: '新产品', summary: '', icon: '✦', tags: [], highlights: [], metrics: [], detail: '', seo: emptySEO(), status: 'draft', order: items.length + 1, updatedAt: new Date().toISOString() })} render={(item, index, setItem) => <>
    {field('标题', item.title, (title) => setItem({ ...item, title }))}
    {field('标识', item.slug, (slug) => setItem({ ...item, slug }))}
    {field('图标', item.icon, (icon) => setItem({ ...item, icon }))}
    {numberField('排序', item.order, (order) => setItem({ ...item, order }))}
    {selectField('状态', item.status, ['published', 'draft', 'hidden'], (status) => setItem({ ...item, status }))}
    {field('标签，逗号分隔', (item.tags || []).join(','), (tags) => setItem({ ...item, tags: split(tags) }))}
    {field('亮点，逗号分隔', (item.highlights || []).join(','), (highlights) => setItem({ ...item, highlights: split(highlights) }))}
    {textareaField('摘要', item.summary, (summary) => setItem({ ...item, summary }))}
    {textareaField('详情', item.detail, (detail) => setItem({ ...item, detail }))}
    <SEOEditor seo={item.seo} update={(seo) => setItem({ ...item, seo })} />
  </>} />
}

function ContentPanel({ title, type, items, update }: { title: string; type: string; items: ContentItem[]; update: (items: ContentItem[]) => void }) {
  return <EditableList items={items} update={update} emptyText={`暂无${title}，点击新增创建内容。`} create={() => ({ id: Date.now(), slug: 'new-content', title: `新${title}`, summary: '', category: title, cover: '', tags: [], body: '', type, recommended: true, seo: emptySEO(), status: 'draft', order: items.length + 1, publishedAt: new Date().toISOString(), updatedAt: new Date().toISOString() })} render={(item, index, setItem) => <>
    {field('标题', item.title, (value) => setItem({ ...item, title: value }))}
    {field('标识', item.slug, (value) => setItem({ ...item, slug: value }))}
    {field('分类', item.category, (value) => setItem({ ...item, category: value }))}
    {field('封面图地址', item.cover, (value) => setItem({ ...item, cover: value }))}
    {numberField('排序', item.order, (value) => setItem({ ...item, order: value }))}
    {selectField('状态', item.status, ['published', 'draft', 'hidden'], (value) => setItem({ ...item, status: value }))}
    {switchField('推荐展示', Boolean(item.recommended), (recommended) => setItem({ ...item, recommended }))}
    {field('标签，逗号分隔', (item.tags || []).join(','), (value) => setItem({ ...item, tags: split(value) }))}
    {field('发布时间', item.publishedAt || '', (publishedAt) => setItem({ ...item, publishedAt }))}
    {textareaField('摘要', item.summary, (value) => setItem({ ...item, summary: value }))}
    {textareaField('正文', item.body, (value) => setItem({ ...item, body: value }))}
    <SEOEditor seo={item.seo} update={(seo) => setItem({ ...item, seo })} />
  </>} />
}

function ResourcesPanel({ data, update }: { data: PublicResources; update: (data: PublicResources) => void }) {
  return <div className="admin-stack"><PanelIntro title="资源下载" text="资料、手册、白皮书等资源会在资源中心展示，可设置是否需要线索登记。"><EditableList items={data.resources} update={(resources) => update({ ...data, resources })} emptyText="暂无资源，点击新增创建资料。" create={() => ({ id: Date.now(), title: '新资源', category: '资料', summary: '', link: '#', order: data.resources.length + 1, status: 'published', slug: 'new-resource', needLead: false, tags: [], publishedAt: new Date().toISOString(), seo: emptySEO() })} render={(item, index, setItem) => <ResourceEditor item={item} setItem={setItem} />} /></PanelIntro><PanelIntro title="FAQ" text="维护官网常见问题，帮助客户自助了解产品、部署与版本更新。"><EditableList items={data.faqs} update={(faqs) => update({ ...data, faqs })} emptyText="暂无 FAQ，点击新增创建问题。" create={() => ({ id: Date.now(), question: '新问题', answer: '答案', category: '产品', sort: data.faqs.length + 1, status: 'published' })} render={(item, index, setItem) => <FAQEditor item={item} setItem={setItem} />} /></PanelIntro></div>
}

function ResourceEditor({ item, setItem }: { item: Resource; setItem: (item: Resource) => void }) {
  return <>
    {field('标题', item.title, (title) => setItem({ ...item, title }))}
    {field('标识', item.slug || '', (slug) => setItem({ ...item, slug }))}
    {field('分类', item.category, (category) => setItem({ ...item, category }))}
    {field('下载/跳转链接', item.link, (link) => setItem({ ...item, link }))}
    {numberField('排序', item.order, (order) => setItem({ ...item, order }))}
    {selectField('状态', item.status, ['published', 'draft', 'hidden'], (status) => setItem({ ...item, status }))}
    {switchField('下载前收集线索', Boolean(item.needLead), (needLead) => setItem({ ...item, needLead }))}
    {field('标签，逗号分隔', (item.tags || []).join(','), (tags) => setItem({ ...item, tags: split(tags) }))}
    {textareaField('摘要', item.summary, (summary) => setItem({ ...item, summary }))}
    <SEOEditor seo={item.seo || emptySEO()} update={(seo) => setItem({ ...item, seo })} />
  </>
}

function FAQEditor({ item, setItem }: { item: FAQ; setItem: (item: FAQ) => void }) {
  return <>
    {field('问题', item.question, (question) => setItem({ ...item, question }))}
    {field('分类', item.category || '', (category) => setItem({ ...item, category }))}
    {numberField('排序', item.sort || 0, (sort) => setItem({ ...item, sort }))}
    {selectField('状态', item.status || 'published', ['published', 'draft', 'hidden'], (status) => setItem({ ...item, status }))}
    {textareaField('答案', item.answer, (answer) => setItem({ ...item, answer }))}
  </>
}

function ReleasePanel({ items, update }: { items: Release[]; update: (items: Release[]) => void }) {
  return <PanelIntro title="DT 企业管理系统版本发布" text="上传的发布包由 https://www.dtcall.cn 托管。保存为已发布后，DT 客户端会从固定更新接口获取版本、下载地址和校验信息。"><>
    <ReleaseAuthorizationManager />
    <EditableList items={items} update={update} emptyText="暂无版本发布，点击新增创建客户部署升级包信息。" create={() => ({ id: Date.now(), version: '1.0.0', title: '新版本发布', summary: '', packageUrl: '', checksum: '', checksumType: 'sha256', manifestUrl: '', target: 'Ubuntu 22.04 x86_64 / Docker Compose', channel: 'stable', platform: 'linux-docker-x64', build: '', packageSize: 0, minSupportedVersion: '1.0.0', forceUpdate: false, dockerImageTags: [], releaseNotesMarkdown: '', status: 'draft', publishedAt: new Date().toISOString(), updatedAt: new Date().toISOString(), highlights: [] })} render={(item, index, setItem) => <>
    {field('版本号', item.version, (version) => setItem({ ...item, version }))}
    {field('标题', item.title, (title) => setItem({ ...item, title }))}
    {field('发布渠道', item.channel || 'stable', (channel) => setItem({ ...item, channel }))}
    {readonlyField('平台标识', 'linux-docker-x64')}
    {field('构建号', item.build || '', (build) => setItem({ ...item, build }))}
    {field('目标环境', item.target, (target) => setItem({ ...item, target }))}
    {selectField('状态', item.status, ['published', 'draft', 'hidden'], (status) => setItem({ ...item, status }))}
    <ReleasePackageUploader release={item} update={setItem} />
    {readonlyField('更新包地址', item.packageUrl, '上传更新包后自动生成')}
    {readonlyField('校验码', item.checksum, '上传更新包后自动生成')}
    {readonlyField('校验算法', item.checksumType || 'sha256')}
    {readonlyField('在线更新检测地址', item.manifestUrl || '', '保存版本后自动生成')}
    {readonlyField('更新包大小（字节）', item.packageSize ? String(item.packageSize) : '', '上传更新包后自动生成')}
    {field('最低可升级版本', item.minSupportedVersion || '', (minSupportedVersion) => setItem({ ...item, minSupportedVersion }))}
    {switchField('是否强制更新', Boolean(item.forceUpdate), (forceUpdate) => setItem({ ...item, forceUpdate }))}
    {field('Docker 镜像标签，逗号分隔', (item.dockerImageTags || []).join(','), (dockerImageTags) => setItem({ ...item, dockerImageTags: split(dockerImageTags) }))}
    {field('发布时间', item.publishedAt, (publishedAt) => setItem({ ...item, publishedAt }))}
    {field('版本亮点，逗号分隔', (item.highlights || []).join(','), (highlights) => setItem({ ...item, highlights: split(highlights) }))}
    {textareaField('版本说明', item.summary, (summary) => setItem({ ...item, summary }))}
    {textareaField('详细发布说明（Markdown）', item.releaseNotesMarkdown || '', (releaseNotesMarkdown) => setItem({ ...item, releaseNotesMarkdown }))}
  </>} />
  </></PanelIntro>
}

function ReleaseAuthorizationManager() {
  const [items, setItems] = useState<ReleaseAuthorization[]>([])
  const [validity, setValidity] = useState('24h')
  const [issued, setIssued] = useState<ReleaseAuthorizationIssue | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function load() {
    setBusy(true)
    setError('')
    try {
      setItems(await api.admin.releaseAuthorizations())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '授权码列表加载失败')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => { void load() }, [])

  async function generate() {
    setBusy(true)
    setError('')
    setNotice('')
    setIssued(null)
    try {
      const authorization = await api.admin.createReleaseAuthorization(validity)
      const { code, ...metadata } = authorization
      setItems((current) => [metadata, ...current])
      setIssued({ ...metadata, code })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '授权码生成失败')
    } finally {
      setBusy(false)
    }
  }

  async function revoke(id: string) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await api.admin.revokeReleaseAuthorization(id)
      const revokedAt = new Date().toISOString()
      setItems((current) => current.map((item) => item.id === id ? { ...item, revokedAt } : item))
      if (issued?.id === id) setIssued(null)
      setNotice('授权码已撤销')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '撤销授权码失败')
    } finally {
      setBusy(false)
    }
  }

  async function copyIssuedCode() {
    if (!issued) return
    try {
      await navigator.clipboard.writeText(issued.code)
      setNotice('授权码已复制')
    } catch {
      setError('无法访问剪贴板，请手动复制授权码。')
    }
  }

  return <section className="admin-card wide release-authorization-manager" aria-labelledby="release-authorization-heading">
    <header className="release-authorization-heading">
      <div><h3 id="release-authorization-heading">外部发布授权</h3><p>为本地发布脚本生成限时授权码。此码只允许上传更新包和追加版本记录。</p></div>
      <div className="release-authorization-controls">
        <label>授权码有效期<select aria-label="授权码有效期" value={validity} onChange={(event) => setValidity(event.target.value)}><option value="1h">1 小时</option><option value="24h">24 小时</option><option value="7d">7 天</option></select></label>
        <button className="primary-action" type="button" onClick={() => void generate()} disabled={busy}>{busy ? '请稍候' : '生成授权码'}</button>
      </div>
    </header>
    {issued ? <div className="release-authorization-issued" aria-live="polite">
      <label>官网发布授权码<input aria-label="官网发布授权码" value={issued.code} readOnly /></label>
      <button className="secondary-action" type="button" onClick={() => void copyIssuedCode()}>复制授权码</button>
      <p>授权码只显示一次，请立即复制并妥善保存。有效至 {formatAuthorizationDate(issued.expiresAt)}；关闭此页后无法再次查看。</p>
    </div> : null}
    {error ? <p className="release-authorization-error" role="alert">{error}</p> : null}
    {notice ? <p className="release-authorization-notice" role="status">{notice}</p> : null}
    <div className="release-authorization-list" aria-live="polite">
      <h4>已签发授权码</h4>
      {items.length ? <ul>{items.map((item) => {
        const expired = Date.parse(item.expiresAt) <= Date.now()
        const inactive = Boolean(item.revokedAt) || expired
        return <li key={item.id}>
          <div><strong>{item.createdBy}</strong><span>签发于 {formatAuthorizationDate(item.createdAt)} · 有效至 {formatAuthorizationDate(item.expiresAt)}</span><span className={inactive ? 'release-authorization-status inactive' : 'release-authorization-status'}>{item.revokedAt ? '已撤销' : expired ? '已过期' : '有效'}</span></div>
          {!inactive ? <button className="ghost-action" type="button" onClick={() => void revoke(item.id)} disabled={busy}>撤销授权码</button> : null}
        </li>
      })}</ul> : <p>{busy ? '正在加载授权码...' : '暂无授权码'}</p>}
      {error && !items.length ? <button className="secondary-action" type="button" onClick={() => void load()} disabled={busy}>重试</button> : null}
    </div>
  </section>
}

function formatAuthorizationDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}

function ReleasePackageUploader({ release, update }: { release: Release; update: (release: Release) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [notice, setNotice] = useState('')

  async function upload() {
    if (!file) return
    if (!release.version.trim()) {
      setNotice('请先填写版本号，再上传更新包。')
      return
    }
    setUploading(true)
    setNotice('')
    try {
      const uploaded = await api.admin.uploadReleasePackage(file, release.version, release.channel || 'stable', release.platform || 'linux-docker-x64')
      update({ ...release, packageUrl: uploaded.packageUrl, packageName: uploaded.packageName, checksum: uploaded.checksum, checksumType: uploaded.checksumType, packageSize: uploaded.packageSize, manifestUrl: uploaded.manifestUrl })
      setNotice('已生成 SHA-256 校验码')
      setFile(null)
    } catch (error) {
      setNotice(error instanceof Error ? error.message : '更新包上传失败')
    } finally {
      setUploading(false)
    }
  }

  return <section className="release-package-uploader full"><div><span>PACKAGE DELIVERY</span><h3>更新包管理</h3><p>上传 Linux Docker ZIP 包后由 www.dtcall.cn 自动生成下载地址、SHA-256 与更新检测地址。保存并发布后，已部署 DT 客户端才能检测、下载并校验更新包。</p></div><div className="release-package-actions"><label>选择更新包<input type="file" accept=".zip,application/zip" onChange={(event) => setFile(event.target.files?.[0] || null)} /></label><button className="secondary-action" type="button" onClick={() => void upload()} disabled={!file || uploading}>{uploading ? '正在上传' : '上传并关联'}</button></div>{release.packageName ? <div className="release-package-current"><strong>{release.packageName}</strong><span>{release.packageSize ? `${Math.ceil(release.packageSize / 1024)} KB` : '等待保存'} · SHA-256</span></div> : null}{notice ? <p className="release-package-notice" role="status">{notice}</p> : null}</section>
}

function LeadPanel({ items, update }: { items: Lead[]; update: (items: Lead[]) => void }) {
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('all')
  const statuses = ['new', 'contacted', 'qualified', 'closed', 'invalid']
  const visibleItems = items.filter((item) => {
    const searchable = [item.name, item.company, item.phone, item.email, item.demandType, item.sourcePath].filter(Boolean).join(' ').toLowerCase()
    return (!query || searchable.includes(query.trim().toLowerCase())) && (status === 'all' || item.status === status)
  })
  const openCount = items.filter((item) => !['closed', 'invalid', 'lost'].includes(item.status || 'new')).length
  const websiteCount = items.filter((item) => Boolean(item.sourcePath?.startsWith('/'))).length
  const updateLead = (index: number, next: Lead) => update(items.map((item, itemIndex) => itemIndex === index ? next : item))

  return <div className="lead-inbox"><section className="lead-inbox-overview"><div><span>WEBSITE INQUIRIES</span><h2>官网咨询申请</h2><p>集中处理用户从申请试用、预约演示和联系我们表单提交的咨询，不作为手工 CRM 录入入口。</p></div><div className="lead-inbox-stats"><span><strong>{openCount}</strong>待处理申请</span><span><strong>{websiteCount}</strong>官网表单来源</span></div></section><section className="lead-inbox-toolbar"><div className="list-filters"><input type="search" aria-label="搜索咨询申请" value={query} placeholder="搜索联系人、公司或来源页面" onChange={(event) => setQuery(event.target.value)} /><select aria-label="筛选申请状态" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">全部状态</option>{statuses.map((item) => <option value={item} key={item}>{statusLabel(item)}</option>)}</select></div><span>显示 {visibleItems.length} / {items.length} 条官网申请</span></section>{visibleItems.length ? <div className="lead-application-list">{visibleItems.map((item) => {
    const index = items.indexOf(item)
    return <article className="lead-application-card" key={item.id || `${item.name}-${index}`}><header><div><span className={`status-chip ${statusClass(item.status || 'new')}`}>{statusLabel(item.status || 'new')}</span><span className="lead-source-label">{item.sourcePath?.startsWith('/') ? '官网表单申请' : '历史手工录入'}</span></div><time>{item.createdAt || '时间未记录'}</time></header><div className="lead-application-main"><div><h3>{item.name || '未命名咨询人'}</h3><p>{item.company || '未填写公司'} · {item.phone || '未填写电话'}{item.email ? ` · ${item.email}` : ''}</p></div><dl><div><dt>来源页面</dt><dd>{item.sourcePath || '未记录来源'}</dd></div><div><dt>申请类型</dt><dd>{item.demandType || '网站咨询'}</dd></div></dl></div><div className="lead-application-fields"><label>跟进状态<select value={item.status || 'new'} onChange={(event) => updateLead(index, { ...item, status: event.target.value })}>{statuses.map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}</select></label><label>申请需求<textarea value={item.message || ''} onChange={(event) => updateLead(index, { ...item, message: event.target.value })} /></label></div><section className="lead-followups"><div className="lead-followups-head"><div><span>FOLLOW-UP</span><h4>跟进记录</h4></div><button type="button" className="secondary-action" onClick={() => updateLead(index, { ...item, followups: [...(item.followups || []), newLeadFollowup()] })}>新增跟进</button></div>{item.followups?.length ? item.followups.map((followup, followupIndex) => <div className="lead-followup-editor" key={`${followup.createdAt}-${followupIndex}`}><span>{followup.createdAt}</span><input aria-label="跟进内容" value={followup.content} placeholder="记录本次沟通情况" onChange={(event) => updateLead(index, { ...item, followups: (item.followups || []).map((current, currentIndex) => currentIndex === followupIndex ? { ...current, content: event.target.value } : current) })} /><input aria-label="下一步动作" value={followup.nextAction} placeholder="下一步动作" onChange={(event) => updateLead(index, { ...item, followups: (item.followups || []).map((current, currentIndex) => currentIndex === followupIndex ? { ...current, nextAction: event.target.value } : current) })} /></div>) : <p className="lead-followup-empty">尚未记录跟进动作，可在联系客户后补充沟通结果和下一步计划。</p>}</section></article>
  })}</div> : <EmptyState text="当前没有匹配的官网咨询申请。用户提交试用或咨询表单后，会自动显示在这里。" />}</div>
}

function SEOPanel({ audit, pages, products, runAudit, auditing }: { audit: SEOAudit | null; pages: Page[]; products: Product[]; runAudit: () => void; auditing: boolean }) {
  const checkedLabel = audit?.online && audit.checkedAt ? `最近在线检测：${audit.checkedAt}` : '尚未执行在线检测，当前仅展示内容配置检查。'
  return <div className="admin-grid-panels"><section className="seo-score seo-audit-action"><div><span>SEO 综合评分</span><strong>{audit?.score || 0}</strong></div><button type="button" className="primary-action" onClick={runAudit} disabled={auditing}>{auditing ? '正在检测...' : '立即在线检测'}</button><p>{checkedLabel}</p></section><div className="admin-card"><h2>待优化项</h2>{audit?.issues.length ? audit.issues.map((item) => <p key={item}>{item}</p>) : <EmptyState text="暂无严重 SEO 问题。" />}</div><div className="admin-card"><h2>优化建议</h2>{audit?.suggestions.map((item) => <p key={item}>{item}</p>)}</div><div className="admin-card wide"><h2>SEO 覆盖</h2><p>在线检测会访问已发布页面的实际地址，检查 HTTP 状态、标题、描述、canonical、robots/noindex 与 H1。当前内容包含页面 {pages.length} 个、产品 {products.length} 个。</p></div></div>
}

function UsersPanel({ users, roles, updateUsers, updateRoles }: { users: AdminUser[]; roles: Role[]; updateUsers: (items: AdminUser[]) => void; updateRoles: (items: Role[]) => void }) {
  return <div className="admin-stack"><PanelIntro title="后台用户" text="维护可登录官网管理后台的用户。修改密码时填写新密码，不修改则留空。"><EditableList items={users} update={updateUsers} emptyText="暂无用户，点击新增创建后台账号。" create={() => ({ id: Date.now(), username: 'new-user', password: '', displayName: '新用户', role: roles[0]?.name || '内容运营', status: 'active', createdAt: new Date().toISOString() })} render={(item, index, setItem) => <>
    {field('账号', item.username, (username) => setItem({ ...item, username }))}
    {field('显示名', item.displayName, (displayName) => setItem({ ...item, displayName }))}
    {selectField('角色', item.role, roles.map((role) => role.name), (role) => setItem({ ...item, role }))}
    {selectField('状态', item.status, ['active', 'disabled'], (status) => setItem({ ...item, status }))}
    {field('新密码', item.password || '', (password) => setItem({ ...item, password }))}
  </>} /></PanelIntro><PanelIntro title="角色权限" text="维护角色名称和权限点，系统管理员建议保留完整权限。"><EditableList items={roles} update={updateRoles} emptyText="暂无角色，点击新增创建角色。" create={() => ({ id: Date.now(), name: '新角色', permissions: [], createdAt: new Date().toISOString() })} render={(item, index, setItem) => <>
    {field('角色名称', item.name, (name) => setItem({ ...item, name }))}
    {field('权限，逗号分隔', (item.permissions || []).join(','), (permissions) => setItem({ ...item, permissions: split(permissions) }))}
  </>} /></PanelIntro></div>
}

function LogsPanel({ items }: { items: OperationLog[] }) {
  return <div className="table-card"><table><thead><tr><th>用户</th><th>动作</th><th>对象</th><th>IP</th><th>时间</th></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td>{item.user}</td><td>{item.action}</td><td>{item.targetType}</td><td>{item.ip}</td><td>{item.createdAt}</td></tr>) : <tr><td colSpan={5}>暂无操作日志</td></tr>}</tbody></table></div>
}

function BackupsPanel({ items, createBackup }: { items: BackupInfo[]; createBackup: () => void }) {
  return <div className="admin-stack"><button className="primary-action" onClick={createBackup}>立即创建备份</button><div className="table-card"><table><thead><tr><th>文件</th><th>大小</th><th>时间</th></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.file}><td>{item.file}</td><td>{Math.ceil(item.size / 1024)} KB</td><td>{item.createdAt}</td></tr>) : <tr><td colSpan={3}>暂无备份，点击上方按钮创建。</td></tr>}</tbody></table></div></div>
}

function PageBlockEditor({ blocks, update }: { blocks: PageBlock[]; update: (blocks: PageBlock[]) => void }) {
  return <section className="seo-editor full"><h3>页面区块</h3><button className="secondary-action" type="button" onClick={() => update([...blocks, newPageBlock()])}>新增区块</button>{blocks.length ? blocks.map((block, index) => <div className="block-editor" key={block.id || index}>
    <div className="editor-card-head"><strong>区块 #{index + 1}</strong><button className="ghost-action" type="button" onClick={() => update(blocks.filter((_, blockIndex) => blockIndex !== index))}>删除</button></div>
    {field('类型', block.type, (type) => updateItem(blocks, update, index, { ...block, type }))}
    {field('标题', block.title, (title) => updateItem(blocks, update, index, { ...block, title }))}
    {field('副标题', block.subtitle, (subtitle) => updateItem(blocks, update, index, { ...block, subtitle }))}
    {numberField('排序', block.order, (order) => updateItem(blocks, update, index, { ...block, order }))}
    {switchField('显示', block.visible, (visible) => updateItem(blocks, update, index, { ...block, visible }))}
    {field('按钮文案', block.cta?.primaryText || '', (primaryText) => updateItem(blocks, update, index, { ...block, cta: { ...block.cta, primaryText } }))}
    {field('按钮链接', block.cta?.primaryLink || '', (primaryLink) => updateItem(blocks, update, index, { ...block, cta: { ...block.cta, primaryLink } }))}
    {textareaField('正文', block.content, (content) => updateItem(blocks, update, index, { ...block, content }))}
  </div>) : <EmptyState text="暂无区块，点击新增区块。" />}</section>
}

function SEOEditor({ seo, update }: { seo: SEO; update: (seo: SEO) => void }) {
  return <section className="seo-editor full"><h3>SEO 设置</h3>{field('SEO 标题', seo.title, (title) => update({ ...seo, title }))}{field('关键词', seo.keywords, (keywords) => update({ ...seo, keywords }))}{textareaField('描述', seo.description, (description) => update({ ...seo, description }))}{field('Canonical', seo.canonical, (canonical) => update({ ...seo, canonical }))}{field('OG 标题', seo.ogTitle, (ogTitle) => update({ ...seo, ogTitle }))}{field('OG 描述', seo.ogDescription, (ogDescription) => update({ ...seo, ogDescription }))}{field('OG 图片', seo.ogImage, (ogImage) => update({ ...seo, ogImage }))}</section>
}

function EditableList<T>({ items, update, create, render, emptyText }: { items: T[]; update: (items: T[]) => void; create: () => T; render: (item: T, index: number, setItem: (item: T) => void) => JSX.Element; emptyText: string }) {
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('all')
  const filtered = items.map((item, index) => ({ item, index })).filter(({ item }) => {
    const record = item as Record<string, unknown>
    const searchable = [record.title, record.label, record.question, record.name, record.username, record.version, record.category, record.slug].filter(Boolean).join(' ').toLowerCase()
    return (!query || searchable.includes(query.trim().toLowerCase())) && (status === 'all' || record.status === status)
  })
  return <div className="editable-list"><div className="list-toolbar"><div className="list-filters"><input type="search" aria-label="搜索内容" value={query} placeholder="搜索标题、名称或标识" onChange={(event) => setQuery(event.target.value)} /><select aria-label="按状态筛选" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">全部状态</option><option value="published">已发布</option><option value="draft">草稿</option><option value="hidden">已隐藏</option><option value="active">启用</option><option value="disabled">停用</option></select></div><div className="list-toolbar-actions"><span>显示 {filtered.length} / {items.length} 条</span><button className="secondary-action" type="button" onClick={() => update([...items, create()])}>新增内容</button></div></div>{items.length ? (filtered.length ? filtered.map(({ item, index }) => <section className="editor-card" key={index}><div className="editor-card-head"><div className="editor-card-title"><span className={`status-chip ${statusClass(itemStatus(item))}`}>{statusLabel(itemStatus(item))}</span><strong>{itemTitle(item, index)}</strong></div><button className="ghost-action" type="button" onClick={() => update(items.filter((_, itemIndex) => itemIndex !== index))}>删除</button></div><div className="admin-form-grid">{render(item, index, (next) => update(items.map((current, itemIndex) => itemIndex === index ? next : current)))}</div></section>) : <EmptyState text="没有匹配的内容，请调整搜索词或状态筛选。" />) : <EmptyState text={emptyText} />}</div>
}

function itemTitle<T>(item: T, index: number) {
  const record = item as Record<string, unknown>
  return String(record.title || record.label || record.question || record.name || record.username || record.version || `条目 #${index + 1}`)
}

function itemStatus<T>(item: T) {
  const record = item as Record<string, unknown>
  return String(record.status || 'draft')
}

function statusLabel(status: string) {
  return ({ published: '已发布', draft: '草稿', hidden: '已隐藏', active: '启用', disabled: '停用', new: '新线索', contacted: '已联系', qualified: '已确认', closed: '已结案', invalid: '无效' } as Record<string, string>)[status] || status
}

function statusClass(status: string) {
  if (status === 'published' || status === 'active' || status === 'closed') return 'success'
  if (status === 'hidden' || status === 'disabled' || status === 'invalid') return 'muted'
  return 'warning'
}

function PanelIntro({ title, text, children }: { title: string; text: string; children: JSX.Element }) {
  return <section className="admin-stack"><div className="admin-card wide"><h2>{title}</h2><p>{text}</p></div>{children}</section>
}

function EmptyState({ text }: { text: string }) {
  return <div className="empty-state">{text}</div>
}

function field(label: string, value: string, update: (value: string) => void) {
  return <label>{label}<input value={value || ''} onChange={(event) => update(event.target.value)} /></label>
}

function readonlyField(label: string, value: string, placeholder = '') {
  return <label>{label}<input value={value || ''} placeholder={placeholder} readOnly /></label>
}

function textareaField(label: string, value: string, update: (value: string) => void) {
  return <label className="full">{label}<textarea value={value || ''} onChange={(event) => update(event.target.value)} /></label>
}

function numberField(label: string, value: number, update: (value: number) => void) {
  return <label>{label}<input type="number" value={Number.isFinite(value) ? value : 0} onChange={(event) => update(Number(event.target.value))} /></label>
}

function switchField(label: string, value: boolean, update: (value: boolean) => void) {
  return <label className="switch-label">{label}<input type="checkbox" checked={value} onChange={(event) => update(event.target.checked)} /></label>
}

function selectField(label: string, value: string, options: string[], update: (value: string) => void) {
  const values = options.length ? options : [value || '']
  return <label>{label}<select value={value || values[0]} onChange={(event) => update(event.target.value)}>{values.map((item) => <option value={item} key={item}>{optionLabel(label, item)}</option>)}</select></label>
}

function optionLabel(label: string, value: string) {
  if (label === '状态') return statusLabel(value)
  if (label === '位置') return value === 'header' ? '顶部导航' : value === 'footer' ? '页脚导航' : value
  if (label === '打开方式') return value === '_self' ? '当前窗口' : value === '_blank' ? '新窗口' : value
  return value
}

function updateItem<T>(items: T[], update: (items: T[]) => void, index: number, next: T) {
  update(items.map((item, itemIndex) => itemIndex === index ? next : item))
}

function split(value: string) {
  return value.split(',').map((item) => item.trim()).filter(Boolean)
}

function emptySEO(): SEO {
  return { title: '', keywords: '', description: '', canonical: '', ogTitle: '', ogDescription: '', ogImage: '', schema: '{}' }
}

function newPageBlock(): PageBlock {
  return { id: Date.now(), type: 'section', title: '新区块', subtitle: '', content: '', image: '', metrics: [], features: [], cta: { title: '', text: '', primaryText: '', primaryLink: '', secondaryText: '', secondaryLink: '' }, order: 1, visible: true, extra: {} }
}

function newLeadFollowup() {
  return { user: '官网运营', content: '', nextAction: '', createdAt: new Date().toLocaleString('zh-CN', { hour12: false }) }
}

function isSaveable(tab: AdminTab) {
  return !['dashboard', 'seo', 'logs', 'backups'].includes(tab)
}
