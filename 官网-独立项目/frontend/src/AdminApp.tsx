import { FormEvent, ReactNode, useEffect, useId, useRef, useState } from 'react'
import type { AdminUser, BackupInfo, ContentItem, DashboardStats, FAQ, Lead, NavigationItem, OperationLog, Page, PageBlock, Product, PublicResources, Release, ReleaseAuthorization, ReleaseAuthorizationIssue, Resource, Role, SEO, SEOAudit, SiteConfig } from './api'
import { api } from './api'

type AdminTab = 'dashboard' | 'site' | 'navigation' | 'pages' | 'products' | 'solutions' | 'cases' | 'news' | 'resources' | 'releases' | 'leads' | 'seo' | 'users' | 'logs' | 'backups'
type AdminNavGroup = '总览' | '内容管理' | '获客增长' | '系统设置'

const permissionOptions = [
  ['dashboard', '经营总览'], ['site', '站点配置'], ['content', '内容管理'],
  ['releases', '版本发布'], ['leads', '咨询申请'], ['seo', 'SEO 体检'],
  ['users', '用户与角色'], ['logs', '操作日志'], ['backups', '数据备份']
] as const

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
      setNotice(tab === 'releases' ? '版本记录已保存' : tab === 'leads' ? '咨询跟进记录已保存' : tab === 'users' ? '后台用户与角色已保存' : '后台配置已保存并发布')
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
        <label className="admin-mobile-navigation">后台页面
          <select aria-label="切换后台页面" value={tab} onChange={(event) => setTab(event.target.value as AdminTab)}>
            {navGroups.map((group) => <optgroup key={group} label={group}>{tabs.filter((item) => item.group === group).map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</optgroup>)}
          </select>
        </label>
        <nav aria-label="后台导航">
          {navGroups.map((group) => <div className="admin-nav-group" key={group}>
            <span className="admin-nav-group-title">{group}</span>
            {tabs.filter((item) => item.group === group).map((item) => (
              <button className={tab === item.key ? 'active' : ''} aria-current={tab === item.key ? 'page' : undefined} key={item.key} onClick={() => setTab(item.key)}><span>{item.label}</span></button>
            ))}
          </div>)}
        </nav>
      </aside>
      <section className="admin-workspace">
        <header className="admin-topbar">
          <div>
            <h1>{tab === 'dashboard' ? '官网经营总览' : currentTab?.label}</h1>
            <p>{currentTab?.desc}</p>
          </div>
          <div className="admin-actions">
            <button className="secondary-action" onClick={() => void loadAll(true)} disabled={loading}>刷新</button>
            {isSaveable(tab) ? <button className="primary-action" onClick={saveCurrent} disabled={loading}>{tab === 'leads' ? '保存跟进记录' : tab === 'users' ? '保存用户与权限' : tab === 'site' ? '保存站点配置' : tab === 'releases' ? '保存版本记录' : '保存并发布'}</button> : null}
            <button className="ghost-action" onClick={logout}>退出</button>
          </div>
        </header>
        {notice ? <div className="admin-notice" role="status">{notice}</div> : null}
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
  return <EditableList label="导航" items={items} update={update} emptyText="暂无导航，点击新增创建顶部或页脚导航。" create={() => ({ id: Date.now(), label: '新导航', path: '/', order: items.length + 1, visible: true, position: 'header', target: '_self' })} render={(item, index, setItem) => <>
    {field('名称', item.label, (label) => setItem({ ...item, label }))}
    {field('路径', item.path, (path) => setItem({ ...item, path }))}
    {selectField('位置', item.position || 'header', ['header', 'footer'], (position) => setItem({ ...item, position }))}
    {selectField('打开方式', item.target || '_self', ['_self', '_blank'], (target) => setItem({ ...item, target }))}
    {numberField('排序', item.order, (order) => setItem({ ...item, order }))}
    {switchField('显示', item.visible, (visible) => setItem({ ...item, visible }))}
  </>} />
}

function PagePanel({ items, update }: { items: Page[]; update: (items: Page[]) => void }) {
  return <EditableList label="页面" items={items} update={update} emptyText="暂无页面，点击新增创建独立页面。" create={() => ({ id: Date.now(), slug: 'new-page', title: '新页面', summary: '', path: '/new-page', seo: emptySEO(), blocks: [newPageBlock()], status: 'draft', updatedAt: new Date().toISOString() })} render={(item, index, setItem) => <>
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
  return <EditableList label="产品" items={items} update={update} emptyText="暂无产品能力，点击新增创建首页产品卡片。" create={() => ({ id: Date.now(), slug: 'new-product', title: '新产品', summary: '', icon: '✦', tags: [], highlights: [], metrics: [], detail: '', seo: emptySEO(), status: 'draft', order: items.length + 1, updatedAt: new Date().toISOString() })} render={(item, index, setItem) => <>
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
  return <EditableList label={title} items={items} update={update} emptyText={`暂无${title}，点击新增创建内容。`} create={() => ({ id: Date.now(), slug: 'new-content', title: `新${title}`, summary: '', category: title, cover: '', tags: [], body: '', type, recommended: true, seo: emptySEO(), status: 'draft', order: items.length + 1, publishedAt: new Date().toISOString(), updatedAt: new Date().toISOString() })} render={(item, index, setItem) => <>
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
  return <div className="admin-stack"><PanelIntro title="资源下载" text="资料、手册、白皮书等资源会在资源中心展示，可设置是否需要线索登记。"><EditableList label="资料" items={data.resources} update={(resources) => update({ ...data, resources })} emptyText="暂无资源，点击新增创建资料。" create={() => ({ id: Date.now(), title: '新资源', category: '资料', summary: '', link: '#', order: data.resources.length + 1, status: 'published', slug: 'new-resource', needLead: false, tags: [], publishedAt: new Date().toISOString(), seo: emptySEO() })} render={(item, index, setItem) => <ResourceEditor item={item} setItem={setItem} />} /></PanelIntro><PanelIntro title="FAQ" text="维护官网常见问题，帮助客户自助了解产品、部署与版本更新。"><EditableList label="常见问题" items={data.faqs} update={(faqs) => update({ ...data, faqs })} emptyText="暂无 FAQ，点击新增创建问题。" create={() => ({ id: Date.now(), question: '新问题', answer: '答案', category: '产品', sort: data.faqs.length + 1, status: 'published' })} render={(item, index, setItem) => <FAQEditor item={item} setItem={setItem} />} /></PanelIntro></div>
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
  const [view, setView] = useState<'versions' | 'authorization'>('versions')
  return <div className="admin-stack">
    <nav className="admin-subnav" aria-label="版本发布功能">
      <button type="button" aria-current={view === 'versions' ? 'page' : undefined} onClick={() => setView('versions')}>版本记录 <span>{items.length}</span></button>
      <button type="button" aria-current={view === 'authorization' ? 'page' : undefined} onClick={() => setView('authorization')}>外部发布授权</button>
    </nav>
    {view === 'authorization' ? <ReleaseAuthorizationManager /> :
    <EditableList label="版本" statuses={['draft', 'published', 'hidden']} columns={[
      { label: '渠道', value: (item) => optionLabel('发布渠道', item.channel || 'stable') },
      { label: '构建号', value: (item) => item.build || '—' },
      { label: '更新包', value: (item) => item.packageUrl ? item.packageName || '已关联' : '未关联' },
      { label: '发布时间', value: (item) => item.status === 'published' ? formatAuthorizationDate(item.publishedAt) : '—' }
    ]} items={items} update={update} emptyText="暂无版本发布，点击新增创建客户部署升级包信息。" create={() => ({ id: Date.now(), version: '1.0.0', title: '新版本发布', summary: '', packageUrl: '', checksum: '', checksumType: 'sha256', manifestUrl: '', target: 'Ubuntu 22.04 x86_64 / Docker Compose', channel: 'stable', platform: 'linux-docker-x64', build: '', packageSize: 0, minSupportedVersion: '1.0.0', forceUpdate: false, dockerImageTags: [], releaseNotesMarkdown: '', status: 'draft', publishedAt: new Date().toISOString(), updatedAt: new Date().toISOString(), highlights: [] })} render={(item, index, setItem) => <>
    {field('版本号', item.version, (version) => setItem({ ...item, version }))}
    {field('标题', item.title, (title) => setItem({ ...item, title }))}
    {selectField('发布渠道', item.channel || 'stable', ['stable', 'beta', 'preview'], (channel) => setItem({ ...item, channel }))}
    {readonlyField('平台标识', 'linux-docker-x64')}
    {field('构建号', item.build || '', (build) => setItem({ ...item, build }))}
    {field('目标环境', item.target, (target) => setItem({ ...item, target }))}
    {selectField('状态', item.status, ['published', 'draft', 'hidden'], (status) => setItem({ ...item, status }))}
    <ReleasePackageUploader release={item} update={setItem} />
    <details className="admin-editor-section full"><summary>校验与兼容性</summary><div className="admin-form-grid">
    {readonlyField('更新包地址', item.packageUrl, '上传更新包后自动生成')}
    {readonlyField('校验码', item.checksum, '上传更新包后自动生成')}
    {readonlyField('校验算法', item.checksumType || 'sha256')}
    {readonlyField('在线更新检测地址', item.manifestUrl || '', '保存版本后自动生成')}
    {readonlyField('更新包大小（字节）', item.packageSize ? String(item.packageSize) : '', '上传更新包后自动生成')}
    {field('最低可升级版本', item.minSupportedVersion || '', (minSupportedVersion) => setItem({ ...item, minSupportedVersion }))}
    {switchField('是否强制更新', Boolean(item.forceUpdate), (forceUpdate) => setItem({ ...item, forceUpdate }))}
    {field('Docker 镜像标签，逗号分隔', (item.dockerImageTags || []).join(','), (dockerImageTags) => setItem({ ...item, dockerImageTags: split(dockerImageTags) }))}
    </div></details>
    {field('发布时间', item.publishedAt, (publishedAt) => setItem({ ...item, publishedAt }))}
    {field('版本亮点，逗号分隔', (item.highlights || []).join(','), (highlights) => setItem({ ...item, highlights: split(highlights) }))}
    {textareaField('版本说明', item.summary, (summary) => setItem({ ...item, summary }))}
    {textareaField('详细发布说明（Markdown）', item.releaseNotesMarkdown || '', (releaseNotesMarkdown) => setItem({ ...item, releaseNotesMarkdown }))}
  </>} />}
  </div>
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
      {items.length ? <div className="admin-table-scroll" role="region" aria-label="授权记录表格" tabIndex={0}>
        <table className="admin-table" aria-label="已签发授权码">
          <thead><tr><th scope="col">签发人</th><th scope="col">签发时间</th><th scope="col">到期时间</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
          <tbody>{items.map((item) => {
            const expired = Date.parse(item.expiresAt) <= Date.now()
            const inactive = Boolean(item.revokedAt) || expired
            return <tr key={item.id}>
              <th scope="row">{item.createdBy}</th>
              <td>{formatAuthorizationDate(item.createdAt)}</td>
              <td>{formatAuthorizationDate(item.expiresAt)}</td>
              <td><StatusBadge value={item.revokedAt ? 'revoked' : expired ? 'expired' : 'valid'} /></td>
              <td>{inactive ? '—' : <button className="admin-row-action" type="button" onClick={() => void revoke(item.id)} disabled={busy}>撤销授权码</button>}</td>
            </tr>
          })}</tbody>
        </table>
      </div> : <p>{busy ? '正在加载授权码…' : '暂无授权码'}</p>}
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

  return <section className="release-package-uploader full"><div><h3>更新包</h3><p>上传 Linux Docker ZIP 包后由 www.dtcall.cn 自动生成下载地址、SHA-256 与更新检测地址。保存并发布后，已部署 DT 客户端才能检测、下载并校验更新包。</p></div><div className="release-package-actions"><label>选择更新包<input type="file" accept=".zip,application/zip" onChange={(event) => setFile(event.target.files?.[0] || null)} /></label><button className="secondary-action" type="button" onClick={() => void upload()} disabled={!file || uploading}>{uploading ? '正在上传' : '上传并关联'}</button></div>{release.packageName ? <div className="release-package-current"><strong>{release.packageName}</strong><span>{release.packageSize ? `${Math.ceil(release.packageSize / 1024)} KB` : '等待保存'} · SHA-256</span></div> : null}{notice ? <p className="release-package-notice" role="status">{notice}</p> : null}</section>
}

function LeadPanel({ items, update }: { items: Lead[]; update: (items: Lead[]) => void }) {
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('all')
  const [editor, setEditor] = useState<{ index: number; draft: Lead } | null>(null)
  const statuses = ['new', 'contacted', 'qualified', 'closed', 'invalid']
  const visibleItems = items.map((item, index) => ({ item, index })).filter(({ item }) => {
    const searchable = [item.name, item.company, item.phone, item.email, item.demandType, item.sourcePath].filter(Boolean).join(' ').toLowerCase()
    return searchable.includes(query.trim().toLowerCase()) && (status === 'all' || (item.status || 'new') === status)
  })
  const openCount = items.filter((item) => !['closed', 'invalid', 'lost'].includes(item.status || 'new')).length
  const websiteCount = items.filter((item) => Boolean(item.sourcePath?.startsWith('/'))).length

  return <div className="lead-inbox">
    <section className="lead-inbox-overview">
      <div><h2>官网咨询申请</h2><p>筛选申请并查看联系信息；跟进记录只在打开对应申请后编辑。</p></div>
      <div className="lead-inbox-stats"><span><strong>{openCount}</strong>待处理</span><span><strong>{websiteCount}</strong>官网来源</span></div>
    </section>
    <section className="admin-register" aria-label="咨询申请列表">
      <div className="admin-list-tools">
        <div className="list-filters">
          <input type="search" aria-label="搜索咨询申请" value={query} placeholder="搜索联系人、公司或来源页面" onChange={(event) => setQuery(event.target.value)} />
          <select aria-label="筛选申请状态" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">全部状态</option>{statuses.map((value) => <option value={value} key={value}>{statusLabel(value)}</option>)}</select>
        </div>
      </div>
      {visibleItems.length ? <div className="admin-table-scroll" role="region" aria-label="咨询申请表格" tabIndex={0}>
        <table className="admin-table" aria-label="咨询申请">
          <thead><tr><th scope="col">联系人</th><th scope="col">公司与联系方式</th><th scope="col">申请类型</th><th scope="col">来源页面</th><th scope="col">提交时间</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
          <tbody>{visibleItems.map(({ item, index }) => <tr key={item.id || index}>
            <th scope="row">{item.name || '未命名咨询人'}</th>
            <td>{item.company || '未填写公司'}<br />{item.phone || '未填写电话'}{item.email ? ` · ${item.email}` : ''}</td>
            <td>{item.demandType || '网站咨询'}</td>
            <td>{item.sourcePath || '未记录'}</td>
            <td>{item.createdAt || '未记录'}</td>
            <td><StatusBadge value={item.status || 'new'} /></td>
            <td><button type="button" className="admin-row-action" onClick={() => setEditor({ index, draft: item })}>查看 / 跟进</button></td>
          </tr>)}</tbody>
        </table>
      </div> : <EmptyState text="当前没有匹配的官网咨询申请。用户提交试用或咨询表单后，会自动显示在这里。" />}
      <footer className="admin-list-footer">显示 {visibleItems.length} / {items.length} 条官网申请</footer>
    </section>
    {editor && <RecordEditor title={`咨询申请 · ${editor.draft.name || '未命名联系人'}`} onClose={() => setEditor(null)} onApply={() => { updateItem(items, update, editor.index, editor.draft); setEditor(null) }}>
      <div className="lead-detail-readonly full"><span>公司</span><strong>{editor.draft.company || '未填写'}</strong><span>联系电话</span><strong>{editor.draft.phone || '未填写'}</strong><span>邮箱</span><strong>{editor.draft.email || '未填写'}</strong><span>来源页面</span><strong>{editor.draft.sourcePath || '未记录'}</strong><span>提交时间</span><strong>{editor.draft.createdAt || '未记录'}</strong></div>
      <label>跟进状态<select value={editor.draft.status || 'new'} onChange={(event) => setEditor((current) => current && { ...current, draft: { ...current.draft, status: event.target.value } })}>{statuses.map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}</select></label>
      <label className="full">申请需求<textarea value={editor.draft.message || ''} onChange={(event) => setEditor((current) => current && { ...current, draft: { ...current.draft, message: event.target.value } })} /></label>
      <section className="lead-followups admin-editor-section full">
        <div className="lead-followups-head"><h3>跟进记录</h3><button type="button" className="secondary-action" onClick={() => setEditor((current) => current && { ...current, draft: { ...current.draft, followups: [...(current.draft.followups || []), newLeadFollowup()] } })}>新增跟进</button></div>
        {editor.draft.followups?.length ? editor.draft.followups.map((followup, followupIndex) => <div className="lead-followup-editor" key={`${followup.createdAt}-${followupIndex}`}>
          <time>{followup.createdAt}</time>
          <label>沟通记录<input aria-label="跟进内容" value={followup.content} placeholder="记录本次沟通情况" onChange={(event) => setEditor((current) => current && ({ ...current, draft: { ...current.draft, followups: (current.draft.followups || []).map((record, index) => index === followupIndex ? { ...record, content: event.target.value } : record) } }))} /></label>
          <label>下一步动作<input aria-label="下一步动作" value={followup.nextAction} placeholder="下一步动作" onChange={(event) => setEditor((current) => current && ({ ...current, draft: { ...current.draft, followups: (current.draft.followups || []).map((record, index) => index === followupIndex ? { ...record, nextAction: event.target.value } : record) } }))} /></label>
        </div>) : <p className="lead-followup-empty">尚未记录跟进动作。</p>}
      </section>
    </RecordEditor>}
  </div>
}

function SEOPanel({ audit, pages, products, runAudit, auditing }: { audit: SEOAudit | null; pages: Page[]; products: Product[]; runAudit: () => void; auditing: boolean }) {
  const checkedLabel = audit?.online && audit.checkedAt ? `最近在线检测：${audit.checkedAt}` : '尚未执行在线检测，当前仅展示内容配置检查。'
  return <div className="admin-grid-panels"><section className="seo-score seo-audit-action"><div><span>SEO 综合评分</span><strong>{audit?.score || 0}</strong></div><button type="button" className="primary-action" onClick={runAudit} disabled={auditing}>{auditing ? '正在检测...' : '立即在线检测'}</button><p>{checkedLabel}</p></section><div className="admin-card"><h2>待优化项</h2>{audit?.issues.length ? audit.issues.map((item) => <p key={item}>{item}</p>) : <EmptyState text="暂无严重 SEO 问题。" />}</div><div className="admin-card"><h2>优化建议</h2>{audit?.suggestions.map((item) => <p key={item}>{item}</p>)}</div><div className="admin-card wide"><h2>SEO 覆盖</h2><p>在线检测会访问已发布页面的实际地址，检查 HTTP 状态、标题、描述、canonical、robots/noindex 与 H1。当前内容包含页面 {pages.length} 个、产品 {products.length} 个。</p></div></div>
}

function UsersPanel({ users, roles, updateUsers, updateRoles }: { users: AdminUser[]; roles: Role[]; updateUsers: (items: AdminUser[]) => void; updateRoles: (items: Role[]) => void }) {
  return <div className="admin-stack"><PanelIntro title="后台用户" text="维护可登录官网管理后台的用户。修改密码时填写新密码，不修改则留空。"><EditableList label="后台用户" columns={[{ label: '账号', value: (item) => item.username }, { label: '角色', value: (item) => item.role }]} items={users} update={updateUsers} emptyText="暂无用户，点击新增创建后台账号。" create={() => ({ id: Date.now(), username: 'new-user', password: '', displayName: '新用户', role: roles[0]?.name || '内容运营', status: 'active', createdAt: new Date().toISOString() })} render={(item, index, setItem) => <>
    {field('账号', item.username, (username) => setItem({ ...item, username }))}
    {field('显示名', item.displayName, (displayName) => setItem({ ...item, displayName }))}
    {selectField('角色', item.role, roles.map((role) => role.name), (role) => setItem({ ...item, role }))}
    {selectField('状态', item.status, ['active', 'disabled'], (status) => setItem({ ...item, status }))}
    <label>新密码<input type="password" autoComplete="new-password" value={item.password || ''} onChange={(event) => setItem({ ...item, password: event.target.value })} /></label>
  </>} /></PanelIntro><PanelIntro title="角色权限" text="维护角色名称和权限点，系统管理员建议保留完整权限。"><EditableList label="角色" columns={[{ label: '权限数量', value: (item) => String(item.permissions?.length ?? 0) }]} items={roles} update={updateRoles} emptyText="暂无角色，点击新增创建角色。" create={() => ({ id: Date.now(), name: '新角色', permissions: [], createdAt: new Date().toISOString() })} render={(item, index, setItem) => <>
    {field('角色名称', item.name, (name) => setItem({ ...item, name }))}
    <fieldset className="permission-picker full"><legend>后台权限</legend>{permissionOptions.map(([permission, label]) => <label key={permission}><input type="checkbox" checked={(item.permissions ?? []).includes(permission)} onChange={(event) => setItem({ ...item, permissions: event.target.checked ? [...(item.permissions ?? []), permission] : (item.permissions ?? []).filter((value) => value !== permission) })} />{label}</label>)}</fieldset>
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

type ListRecord = { id?: number; status?: string; visible?: boolean; title?: string; label?: string; question?: string; name?: string; displayName?: string; username?: string; version?: string; category?: string; slug?: string; path?: string }
type ListColumn<T> = { label: string; value: (item: T) => ReactNode }

function EditableList<T extends ListRecord>({ items, update, create, render, emptyText, columns, statuses, label = '内容', search, editLabel = '编辑' }: {
  items: T[]
  update: (items: T[]) => void
  create?: () => T
  render: (item: T, index: number, setItem: (item: T) => void) => JSX.Element
  emptyText: string
  columns?: ListColumn<T>[]
  statuses?: string[]
  label?: string
  search?: (item: T) => string
  editLabel?: string
}) {
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('all')
  const [editor, setEditor] = useState<{ index: number; draft: T } | null>(null)
  const [page, setPage] = useState(1)
  const availableStatuses = [...new Set([...(statuses || []), ...items.map(itemStatus).filter(Boolean)])]
  const filtered = items.map((item, index) => ({ item, index })).filter(({ item }) => {
    const text = search?.(item) || [item.title, item.label, item.question, item.name, item.displayName, item.username, item.version, item.category, item.slug, item.path].filter(Boolean).join(' ')
    return text.toLowerCase().includes(query.trim().toLowerCase()) && (status === 'all' || itemStatus(item) === status)
  })
  const pageSize = 12
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const currentPage = Math.min(page, pageCount)
  const shown = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize)
  const fields = columns || [{ label: '标识 / 分类', value: (item: T) => item.path || item.category || item.slug || item.username || '—' }]

  function apply() {
    if (!editor) return
    if (editor.index === -1) {
      update([editor.draft, ...items])
      setQuery('')
      setStatus('all')
      setPage(1)
    } else {
      updateItem(items, update, editor.index, editor.draft)
    }
    setEditor(null)
  }

  function remove() {
    if (!editor || !window.confirm(`移除「${itemTitle(editor.draft)}」？保存更改后生效。`)) return
    update(items.filter((_, index) => index !== editor.index))
    setEditor(null)
  }

  return <section className="admin-register" aria-label={`${label}列表`}>
    <div className="admin-list-tools">
      <div className="list-filters">
        <input type="search" aria-label={`搜索${label}`} value={query} placeholder={`搜索${label}`} onChange={(event) => { setQuery(event.target.value); setPage(1) }} />
        {availableStatuses.length > 0 && <select aria-label="按状态筛选" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1) }}>
          <option value="all">全部状态</option>{availableStatuses.map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}
        </select>}
      </div>
      {create && <button className="primary-action" type="button" onClick={() => setEditor({ index: -1, draft: create() })}>新增{label}</button>}
    </div>
    {shown.length ? <div className="admin-table-scroll" role="region" aria-label={`${label}表格`} tabIndex={0}>
      <table className="admin-table" aria-label={label}>
        <thead><tr><th scope="col">{label === '版本' ? '版本 / 标题' : '名称'}</th>{fields.map((field) => <th scope="col" key={field.label}>{field.label}</th>)}{availableStatuses.length > 0 && <th scope="col">状态</th>}<th scope="col">操作</th></tr></thead>
        <tbody>{shown.map(({ item, index }) => <tr key={item.id ?? index}>
          <th scope="row">{item.version && <small className="admin-version">{item.version}</small>}{itemTitle(item)}</th>
          {fields.map((field) => <td key={field.label}>{field.value(item)}</td>)}
          {availableStatuses.length > 0 && <td>{itemStatus(item) ? <StatusBadge value={itemStatus(item)} /> : '—'}</td>}
          <td><button className="admin-row-action" type="button" onClick={() => setEditor({ index, draft: item })}>{editLabel}</button></td>
        </tr>)}</tbody>
      </table>
    </div> : <EmptyState text={items.length ? '没有匹配的记录，请调整筛选条件。' : emptyText} />}
    <footer className="admin-list-footer"><span>匹配 {filtered.length} / 共 {items.length} 条</span>{pageCount > 1 && <div className="admin-pagination">
      <button type="button" className="secondary-action" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>上一页</button>
      <span>{currentPage} / {pageCount}</span>
      <button type="button" className="secondary-action" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}>下一页</button>
    </div>}</footer>
    {editor && <RecordEditor title={editor.index < 0 ? `新增${label}` : `${editLabel} · ${itemTitle(items[editor.index] || editor.draft)}`} onClose={() => setEditor(null)} onApply={apply} onRemove={create && editor.index >= 0 ? remove : undefined}>
      {render(editor.draft, editor.index, (draft) => setEditor((current) => current && { ...current, draft }))}
    </RecordEditor>}
  </section>
}

function RecordEditor({ title, onClose, onApply, onRemove, children }: { title: string; onClose: () => void; onApply: () => void; onRemove?: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => { dialog.current?.showModal() }, [])
  return <dialog ref={dialog} className="admin-record-editor" aria-labelledby={titleId} onClose={onClose}>
    <form onSubmit={(event) => { event.preventDefault(); onApply() }}>
      <header><h2 id={titleId}>{title}</h2><button type="button" className="ghost-action" onClick={() => dialog.current?.close()}>关闭</button></header>
      <div className="admin-form-grid admin-record-fields">{children}</div>
      <footer>
        <span className="admin-editor-hint">应用后，请在页面顶部保存。</span>
        {onRemove && <button type="button" className="admin-remove-action" onClick={onRemove}>删除</button>}
        <div className="admin-record-actions"><button type="button" className="secondary-action" onClick={() => dialog.current?.close()}>取消</button><button className="primary-action" type="submit">应用修改</button></div>
      </footer>
    </form>
  </dialog>
}

function itemTitle(item: ListRecord) {
  return item.title || item.label || item.question || item.displayName || item.name || item.username || item.version || '未命名'
}

function itemStatus(item: ListRecord) {
  return item.status || (typeof item.visible === 'boolean' ? item.visible ? 'active' : 'hidden' : '')
}

function StatusBadge({ value }: { value: string }) {
  return <span className={`status-chip ${statusClass(value)}`}>{statusLabel(value)}</span>
}

function statusLabel(status: string) {
  return ({ published: '已发布', draft: '草稿', hidden: '已隐藏', active: '启用', disabled: '停用', new: '新线索', contacted: '已联系', qualified: '已确认', closed: '已结案', invalid: '无效', valid: '有效', revoked: '已撤销', expired: '已过期' } as Record<string, string>)[status] || status
}

function statusClass(status: string) {
  if (status === 'published' || status === 'active' || status === 'closed' || status === 'valid') return 'success'
  if (status === 'hidden' || status === 'disabled' || status === 'invalid' || status === 'revoked' || status === 'expired') return 'muted'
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
  const values = options.length ? value && !options.includes(value) ? [...options, value] : options : [value || '']
  return <label>{label}<select value={value || values[0]} onChange={(event) => update(event.target.value)}>{values.map((item) => <option value={item} key={item}>{optionLabel(label, item)}</option>)}</select></label>
}

function optionLabel(label: string, value: string) {
  if (label === '状态') return statusLabel(value)
  if (label === '发布渠道') return ({ stable: '稳定版', beta: '测试版', preview: '预览版' } as Record<string, string>)[value] || value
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
