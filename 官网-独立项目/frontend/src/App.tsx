import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
import { AdminApp } from './AdminApp'
import { GenericPage, HomePage, PhoneLinks } from './HomePage'
import { useDocumentSEO, usePublicData } from './hooks'
import { UpdatesPage } from './UpdatesPage'
import './styles.css'
import './admin-workspace.css'
import './public-site.css'

function PublicShell() {
  const { data, loading, error, reload } = usePublicData()
  const location = useLocation()
  const normalizedSlug = location.pathname.replace(/^\/|\/$/g, '') || 'home'
  const slug = normalizedSlug === 'products' ? 'product' : normalizedSlug
  const page = data?.pages[slug] || data?.home

  useDocumentSEO(data?.site, page)

  if (loading) return <Loading />
  if (error || !data) return <ErrorState message={error || '官网数据加载失败'} retry={reload} />

  return (
    <div className="public-site">
      <a className="skip-link" href="#main-content">跳到正文</a>
      <Header data={data} />
      <Routes>
        <Route path="/" element={<HomePage data={data} />} />
        <Route path="/product" element={<GenericPage kind="product" title={data.pages.product?.title || '产品能力'} blocks={data.pages.product?.blocks || data.home.blocks} items={data.products} />} />
        <Route path="/products" element={<GenericPage kind="product" title={data.pages.product?.title || '产品能力'} blocks={data.pages.product?.blocks || data.home.blocks} items={data.products} />} />
        <Route path="/solutions" element={<GenericPage kind="solutions" title={data.pages.solutions?.title || '解决方案'} blocks={data.pages.solutions?.blocks || data.home.blocks} items={data.solutions} />} />
        <Route path="/cases" element={<GenericPage kind="cases" title={data.pages.cases?.title || '客户案例'} blocks={data.pages.cases?.blocks || data.home.blocks} items={data.cases} />} />
        <Route path="/news" element={<GenericPage kind="news" title={data.pages.news?.title || '新闻动态'} blocks={data.pages.news?.blocks || data.home.blocks} items={data.news} />} />
        <Route path="/resources" element={<GenericPage kind="resources" title={data.pages.resources?.title || '帮助资源'} blocks={data.pages.resources?.blocks || data.home.blocks} items={data.resources.resources} faqs={data.resources.faqs} />} />
        <Route path="/updates" element={<UpdatesPage data={data} />} />
        <Route path="/contact" element={<GenericPage title={data.pages.contact?.title || '联系我们'} blocks={data.pages.contact?.blocks || []} faqs={data.resources.faqs} contact={data.site} />} />
        <Route path="*" element={<GenericPage title="DT 企业智能管理系统" blocks={data.home.blocks} />} />
      </Routes>
      <Footer data={data} />
    </div>
  )
}

function Header({ data }: { data: NonNullable<ReturnType<typeof usePublicData>['data']> }) {
  const { pathname } = useLocation()
  const updateItem = data.navigation.find((item) => item.path === '/updates')
  const links = [...data.navigation.filter((item) => item.path !== '/updates'), {
    id: updateItem?.id ?? -1,
    label: '更新日志',
    path: '/updates',
    order: updateItem?.order ?? 7,
    visible: true,
    position: 'header',
    target: '_self'
  }].filter((item) => item.visible).sort((a, b) => a.order - b.order).map((item) => (
    <a key={item.path} href={item.path.startsWith('/') ? item.path : `#${item.path}`} target={item.target || '_self'} rel={item.target === '_blank' ? 'noreferrer' : undefined} aria-current={pathname === item.path ? 'page' : undefined}>{item.label}</a>
  ))
  return (
    <header className="site-header">
      <div className="header-inner">
        <a className="brand" href="/" aria-label="返回首页">
          <span>{data.site.logo}</span>
          <strong>{data.site.name}</strong>
        </a>
        <nav className="site-nav" aria-label="官网主导航">{links}</nav>
        <div className="header-actions">
          <a className="header-update" href="/updates" aria-current={pathname === '/updates' ? 'page' : undefined}>更新中心 <i className="site-arrow" aria-hidden="true" /></a>
          <details className="mobile-nav">
            <summary aria-label="官网菜单"><i aria-hidden="true" /></summary>
            <nav aria-label="官网移动导航" onClick={(event) => { if ((event.target as HTMLElement).closest('a')) event.currentTarget.parentElement?.removeAttribute('open') }}>{links}</nav>
          </details>
        </div>
      </div>
    </header>
  )
}

function Footer({ data }: { data: NonNullable<ReturnType<typeof usePublicData>['data']> }) {
  return (
    <footer className="site-footer">
      <div>
        <strong>{data.site.name}</strong>
        <p>{data.site.description}</p>
      </div>
      <div>
        {data.site.company && <span>{data.site.company}</span>}
        {data.site.phone && <span><PhoneLinks phone={data.site.phone} /></span>}
        {data.site.email && <a href={`mailto:${data.site.email}`}>{data.site.email}</a>}
        {data.site.address && <span>{data.site.address}</span>}
      </div>
      <div>
        <span>CRM / 合同 / 财务 / 项目 / OA 一体化</span>
        <span>私有化部署</span>
        <span>官网更新中心</span>
      </div>
      <div>
        <a href="/sitemap.xml">Sitemap</a>
        <a href="/robots.txt">Robots</a>
        <a href="/updates">版本更新</a>
      </div>
      <small>{data.site.icp} · © {new Date().getFullYear()} DT Enterprise Intelligence Platform</small>
    </footer>
  )
}

function Loading() {
  return <main className="loading-screen"><div className="loading-orb" /><strong>正在加载 DT 官网</strong></main>
}

function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return <main className="loading-screen"><strong>{message}</strong><button className="primary-action" onClick={retry}>重新加载</button></main>
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/admin/*" element={<AdminApp />} />
        <Route path="*" element={<PublicShell />} />
      </Routes>
    </BrowserRouter>
  )
}
