import { FormEvent, Fragment, useRef, useState } from 'react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { useGSAP } from '@gsap/react'
import type { ContentItem, FAQ, Lead, PageBlock, Product, PublicData, Release, Resource, SiteConfig } from './api'
import { api } from './api'

gsap.registerPlugin(useGSAP, ScrollTrigger)

type HomePageProps = {
  data: PublicData
}

type GenericPageProps = {
  kind?: 'product' | 'solutions' | 'cases' | 'news' | 'resources'
  title: string
  blocks: PageBlock[]
  items?: GenericPageItem[]
  faqs?: FAQ[]
  contact?: SiteConfig
  updates?: boolean
}

type GenericPageItem = Product | ContentItem | Resource | Release

const trustSignals = [
  { label: '私有化部署', value: 'Linux / Docker Compose' },
  { label: '在线更新', value: '官网更新中心 + 离线 ZIP' },
  { label: '权限审计', value: '角色权限 / 操作留痕 / 数据隔离' },
  { label: 'AI 协同', value: '工作流、知识库、智能建议' },
  { label: '统一数据底座', value: 'CRM、合同、财务、项目、OA 一体化' }
]

const productSurfaces = [
  {
    id: 'workspace-overview',
    label: '经营总览',
    title: '管理层看板',
    text: '订单、合同、审批、项目状态集中呈现，让关键经营动作更容易被看见。',
    image: '/product-shots/operations-overview.png'
  },
  {
    id: 'workspace-files',
    label: '企业网盘',
    title: '资料协同中心',
    text: '文件上传、下载、分享、收藏和回收在同一工作界面闭环处理。',
    image: '/product-shots/drive-workspace.png'
  },
  {
    id: 'workspace-delivery',
    label: '项目交付',
    title: '交付进度总览',
    text: '项目状态、分类、计划与导出操作集中管理，适合持续推进交付过程。',
    image: '/product-shots/project-progress.png'
  }
]

const capabilityFallback = [
  { title: 'CRM 客户增长', text: '统一线索、客户、商机、跟进与回款视图，帮助销售团队减少重复录入与状态失真。', icon: 'CRM' },
  { title: '合同财务协同', text: '把合同审批、收付款、发票、费用与利润看板串成同一条经营链路。', icon: 'FIN' },
  { title: '项目交付管理', text: '让项目计划、任务进度、风险预警和交付节点在同一套系统里持续同步。', icon: 'PM' },
  { title: 'OA 流程在线化', text: '围绕组织、权限和流程表单构建统一协同网络，让流程真正留痕、可追踪。', icon: 'OA' },
  { title: 'AI 智能协同', text: '通过知识库问答、业务意图识别和智能建议，提升团队处理复杂流程的效率。', icon: 'AI' },
  { title: '更新中心能力', text: '支持官网检测升级、版本目录切换、失败回滚和离线导入 ZIP 包。', icon: 'UPD' }
]

const shotLabels = {
  'customer-crm': '销售线索中心',
  'customer-orders': '销售订单',
  'contract-list': '销售合同',
  'finance-center': '财务管理台',
  'invoice-list': '发票管理',
  'production-dashboard': '生产管理工作台',
  'project-progress': '项目进度列表',
  'ai-workflow-list': 'AI 工作流列表',
  'ai-knowledge-base': '知识库管理',
  'approval-center': '我的审批',
  'approval-flows': '审批流程管理',
  'drive-workspace': '企业网盘工作台',
  'disk-personal': '个人文件',
  'business-dashboard': '经营增长驾驶舱',
  'operations-overview': '业务数据总览',
  'role-management': '角色与权限管理'
}

type ProductShot = keyof typeof shotLabels

const productGallery: Partial<Record<string, ProductShot[]>> = {
  crm: ['customer-crm', 'customer-orders'],
  'contract-finance': ['contract-list', 'finance-center', 'invoice-list'],
  'production-project': ['production-dashboard', 'project-progress'],
  'ai-workflow': ['ai-workflow-list', 'ai-knowledge-base'],
  'oa-collaboration': ['approval-center', 'approval-flows'],
  'enterprise-drive': ['drive-workspace', 'disk-personal'],
  'business-dashboard': ['business-dashboard', 'operations-overview'],
  'security-deployment': ['role-management']
}

const moduleWorkflows: Partial<Record<string, string>> = {
  crm: '销售团队在销售线索中心筛选、分配和跟进线索，再将有效线索转入客户档案或商机。销售订单页可按客户、状态和日期核对履约进度。',
  'contract-finance': '业务人员可查询销售合同的金额与审核状态。财务人员从财务管理台处理订单账款、费用和开票，并在发票列表核对客户、开票金额与回款状态。',
  'production-project': '生产负责人从工作台查看生产计划，并进入物料、质量和设备管理。项目负责人可对照客户、负责人、起止日期与交付进度，跟进延期和优先事项。',
  'ai-workflow': '管理员可在工作流列表维护草稿与已发布流程，在知识库中管理检索资料和访问范围。可从订单字段校验、项目日报整理等单一任务开始评估。',
  'oa-collaboration': '员工可从「我的审批」查看申请状态并进入详情。流程管理员可按业务类型维护审批步骤，统一报销、采购和工作汇报等申请的处理路径。',
  'enterprise-drive': '团队可通过网盘工作台查看近期文件和收藏。项目资料、合同附件与操作手册可按业务归档，并按协作范围共享，便于交付与交接时查找。',
  'business-dashboard': '管理层可按日期范围和可见组织查看业务数据。在业务总览核对客户、合同与订单等指标，再到经营驾驶舱查看客户转化和订单价值。',
  'security-deployment': '管理员可按职责配置角色权限，并结合操作留痕追溯关键变更。评估私有化部署时，可与实施团队确认各组织的数据访问范围和目标运行环境。'
}

const contentShots: Record<Exclude<NonNullable<GenericPageProps['kind']>, 'product'>, Partial<Record<string, ProductShot>>> = {
  solutions: {
    'manufacturing-digital-management': 'production-dashboard',
    'sales-growth-management': 'customer-crm',
    'project-delivery-control': 'project-progress'
  },
  cases: {
    'equipment-manufacturing-case': 'production-dashboard',
    'service-group-operation-case': 'business-dashboard'
  },
  news: {
    'ai-workflow-upgrade': 'ai-workflow-list',
    'integrated-management-system-value': 'operations-overview',
    'contract-payment-digital-loop': 'finance-center'
  },
  resources: {
    'management-system-whitepaper': 'operations-overview',
    'product-manual': 'operations-overview'
  }
}

const scenarioCards = [
  {
    title: '销售与经营协同',
    desc: '打通线索、客户、合同、回款、经营看板，让增长过程不再分散在多个系统里。',
    bullets: ['销售漏斗更透明', '回款预测更准确', '客户资产更完整']
  },
  {
    title: '项目与交付管理',
    desc: '把合同履约、项目里程碑、费用与交付风险放在统一视图里，让管理层看见全过程。',
    bullets: ['进度节点实时同步', '交付异常提前预警', '交付复盘可追踪']
  },
  {
    title: '财务与流程治理',
    desc: '通过审批、费用、发票、付款与利润分析联动，提高财务协同效率与经营控制力。',
    bullets: ['审批更快', '数据口径更统一', '利润分析更及时']
  }
]

const deploymentAdvantages = [
  '官网固定域名检测更新',
  'Linux + Docker Compose 标准交付',
  '版本目录切换与健康检查',
  '离线 ZIP 导入与回滚恢复',
]

export function HomePage({ data }: HomePageProps) {
  const pageRef = useRef<HTMLElement>(null)
  const [chapter, setChapter] = useState(0)

  const homeBlocks = data.home.blocks || []
  const hero = homeBlocks.find((block) => block.type === 'hero')
  const heroTitle = hero?.title || '企业一体化智能管理平台'
  const valueBlock = homeBlocks.find((block) => block.type === 'value' || block.type === 'feature-grid')
  const featuredSolutions = data.solutions.slice(0, 3)
  const featuredCases = data.cases.slice(0, 2)
  const featuredNews = data.news.slice(0, 3)
  const featuredRelease = data.releases[0]
  const faqItems = (data.resources?.faqs || []).slice(0, 4)
  const capabilityCards = (valueBlock?.features?.length ? valueBlock.features.map((feature) => ({
    title: feature.title,
    text: feature.text,
    icon: feature.icon
  })) : capabilityFallback).slice(0, 6)

  useGSAP(
    () => {
      const media = gsap.matchMedia()
      media.add('(min-width: 900px) and (min-height: 560px) and (prefers-reduced-motion: no-preference)', () => {
        gsap.fromTo('.opening-window', { scale: 0.93, y: 30, rotateX: 17, transformPerspective: 1050 }, {
          scale: 1, y: -38, rotateX: 0, ease: 'none',
          scrollTrigger: { trigger: '#home', start: 'top 64px', end: 'bottom 60%', scrub: 0.45 }
        })
        gsap.fromTo('.story-progress', { scaleX: 0 }, {
          scaleX: 1, ease: 'none',
          scrollTrigger: { trigger: '.story-chapters', start: 'top 63%', end: 'bottom 63%', scrub: true }
        })
        pageRef.current?.querySelectorAll('.story-chapter').forEach((trigger, index) => {
          ScrollTrigger.create({
            trigger, start: 'top 63%', end: 'bottom 63%',
            onToggle: ({ isActive }) => { if (isActive) setChapter(index) },
            onRefresh: ({ isActive }) => { if (isActive) setChapter(index) }
          })
        })
      })
      media.add('(min-width: 900px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)', () => {
        const opening = pageRef.current?.querySelector<HTMLElement>('.opening')
        const signal = opening?.querySelector('.stage-signal')
        if (!opening || !signal) return
        const moveX = gsap.quickTo(signal, 'x', { duration: 0.65, ease: 'power3.out' })
        const moveY = gsap.quickTo(signal, 'y', { duration: 0.65, ease: 'power3.out' })
        const move = (event: PointerEvent) => {
          if (event.pointerType !== 'mouse') return
          const bounds = opening.getBoundingClientRect()
          moveX((event.clientX - bounds.left) / bounds.width * 112 - 56)
          moveY((event.clientY - bounds.top) / bounds.height * 68 - 34)
        }
        const reset = () => { moveX(0); moveY(0) }
        opening.addEventListener('pointermove', move)
        opening.addEventListener('pointerleave', reset)
        return () => {
          opening.removeEventListener('pointermove', move)
          opening.removeEventListener('pointerleave', reset)
        }
      })
      return () => media.revert()
    },
    { scope: pageRef }
  )

  return (
    <main ref={pageRef} id="main-content" className="public-home" tabIndex={-1}>
      <section id="home" className="opening">
        <div className="stage-signal" aria-hidden="true"><i /><i /><i /></div>
        <div className="section-shell opening-inner">
          <div className="opening-copy">
            <h1>{heroTitle === '企业一体化智能管理平台' ? <><span>企业一体化</span><span>智能管理平台</span></> : heroTitle}</h1>
            <div className="opening-intro">
              <p>{hero?.subtitle || '在同一个工作台管理客户、合同、财务、项目和 OA，并接入 AI 工作流。'}</p>
              <div className="opening-actions">
                <a className="primary-action" href="#contact">预约专属演示 <i className="site-arrow" aria-hidden="true" /></a>
                <a className="secondary-action" href="#experience">滚动探索 <i className="site-arrow down" aria-hidden="true" /></a>
              </div>
            </div>
          </div>
          <div className="opening-stage">
            <figure className="opening-window">
              <figcaption className="window-bar"><i aria-hidden="true" /><span>{data.site.name}</span><strong>产品界面 · 演示数据</strong></figcaption>
              <img src="/product-shots/operations-overview.png" alt="DT 经营总览，展示客户、合同、项目和审批指标（演示数据）" width={1360} height={775} />
            </figure>
          </div>
        </div>
      </section>

      <section className="section-shell trust-strip reveal-card">
        {trustSignals.map((item) => (
          <article key={item.label} className="trust-card">
            <strong>{item.label}</strong>
            <span>{item.value}</span>
          </article>
        ))}
      </section>

      <section id="experience" className="product-story" aria-labelledby="experience-title">
        <div className="section-shell">
        <div className="section-heading story-heading">
          <h2 id="experience-title">走进真实的 DT 工作台</h2>
          <p>{hero?.content || '从经营看板到文件协作和项目交付，关键工作都能在同一套系统中完成。'}</p>
        </div>
        <div className="story-layout">
          <div className="story-chapters">
            {productSurfaces.map((item, index) => (
              <article className="story-chapter" id={item.id} key={item.id} data-current={chapter === index}>
                <span className="chapter-index" aria-hidden="true">0{index + 1}</span>
                <h3>{item.title}</h3>
                <p>{item.text}</p>
                <img className="story-inline" src={item.image} alt={`${item.label}产品界面（演示数据）`} loading="lazy" />
              </article>
            ))}
          </div>
          <div className="story-stage" data-testid="story-stage" data-active={chapter}>
            <div className="story-meter" aria-hidden="true"><i className="story-progress" /></div>
            <figure className="story-screens" role="img" aria-label={`当前展示：${productSurfaces[chapter].label}（演示数据）`}>
              {productSurfaces.map((item, index) => (
                <img key={item.image} src={item.image} alt="" data-current={chapter === index} decoding="async" />
              ))}
            </figure>
          </div>
        </div>
        </div>
      </section>

      <section id="products" className="section-shell capability-section">
        <div className="section-heading reveal-card">
          <h2>覆盖 CRM、合同、财务、项目、OA 的一体化经营能力</h2>
          <p>不是把多个孤立工具拼在一起，而是基于统一权限、统一流程、统一数据底座，构建真正可持续演进的企业管理平台。</p>
        </div>
        <div className="capability-grid">
          {capabilityCards.map((item) => (
            <article className="capability-card reveal-card" key={item.title}>
              <div className="capability-icon">{item.icon}</div>
              <h3>{item.title}</h3>
              <p>{item.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="section-shell architecture-section">
        <div className="value-panel reveal-card">
          <div className="value-copy">
            <h2>{valueBlock?.title || '把复杂经营链路收束到同一张管理网络里'}</h2>
            <p>{valueBlock?.subtitle || '当 CRM、合同、财务、项目、OA 分散在不同系统里，真正被浪费的是协同效率、数据可信度与管理层的判断速度。'}</p>
            <p>{valueBlock?.content || 'DT 用统一角色权限、流程引擎、数据归档、经营看板和 AI 协同能力，把企业关键业务重新组织成一条连续、透明、可追踪的经营路径。'}</p>
          </div>
          <div className="architecture-board">
            <div className="board-track">
              <span>线索</span>
              <span>合同</span>
              <span>回款</span>
              <span>项目</span>
              <span>交付</span>
              <span>复盘</span>
            </div>
            <div className="board-insight">
              <strong>统一流程 + 统一数据 + AI 协同</strong>
              <p>让管理层看到的不只是局部模块，而是完整经营路径。</p>
            </div>
          </div>
        </div>
      </section>

      <section id="solutions" className="section-shell scenario-section">
        <div className="section-heading reveal-card">
          <h2>从销售到交付的应用场景</h2>
          <p>无论你更关注销售经营、项目交付，还是财务协同与组织治理，平台都能围绕同一套数据和流程持续升级。</p>
        </div>
        <div className="scenario-grid">
          {scenarioCards.map((item) => (
            <article className="scenario-card reveal-card" key={item.title}>
              <h3>{item.title}</h3>
              <p>{item.desc}</p>
              <ul>
                {item.bullets.map((bullet) => <li key={bullet}>{bullet}</li>)}
              </ul>
            </article>
          ))}
        </div>
        <div className="solution-spotlight reveal-card">
          {featuredSolutions.map((solution) => (
            <article key={solution.id} className="spotlight-card">
              <div className="article-cover">{solution.category}</div>
              <h3>{solution.title}</h3>
              <p>{solution.summary}</p>
              <div className="tag-row">
                {solution.tags.slice(0, 3).map((tag) => <span key={tag}>{tag}</span>)}
              </div>
            </article>
          ))}
        </div>
      </section>

      <section id="cases" className="section-shell proof-section">
        <div className="section-heading reveal-card">
          <h2>客户不是买功能列表，而是买更清晰的经营结果</h2>
          <p>我们更强调管理结果、流程透明度、回款节奏、交付可控性和组织协同质量，而不只是单个模块上线。</p>
        </div>
        <div className="proof-grid">
          {featuredCases.map((item) => (
            <article className="proof-card reveal-card" key={item.id}>
              <div className="proof-top">
                <span>{item.category}</span>
                <strong>{item.title}</strong>
              </div>
              <p>{item.summary}</p>
              <div className="tag-row">
                {item.tags.slice(0, 3).map((tag) => <span key={tag}>{tag}</span>)}
              </div>
            </article>
          ))}
          <article className="proof-stat-card reveal-card">
            <h3>统一客户、合同、财务、项目与 OA 后，管理动作才真正可追踪、可优化。</h3>
            <div className="proof-stat-list">
              <span>更快识别交付风险</span>
              <span>更清晰掌握回款节奏</span>
              <span>更稳定沉淀客户资产</span>
            </div>
          </article>
        </div>
      </section>

      <section id="updates" className="deployment-band">
        <div className="section-shell deployment-section">
          <div className="deployment-copy">
            <h2>独立部署，持续更新</h2>
            <p>部署后，可在已安装的 DT 系统内检测版本并一键在线升级。官网更新中心提供发布记录和可用的离线 ZIP 更新包。</p>
            <ul className="deployment-list">
              {deploymentAdvantages.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </div>
          <div className="release-preview">
            <div className="deployment-card-head">
              <h3>{featuredRelease?.title || '更新中心'}</h3>
              {featuredRelease && <b className="version-pill">{featuredRelease.version}</b>}
            </div>
            <p>{featuredRelease?.summary || '暂无已发布版本。'}</p>
            {featuredRelease?.target && <p>适用环境：{featuredRelease.target}</p>}
            <a className="primary-action" href="/updates">进入更新中心 <i className="site-arrow" aria-hidden="true" /></a>
          </div>
        </div>
      </section>

      <section id="news" className="section-shell insights-section">
        <div className="section-heading reveal-card">
          <h2>产品动态与管理实践</h2>
          <p>了解产品进展、私有化部署和企业管理实践。</p>
        </div>
        <div className="news-grid">
          {featuredNews.map((item) => (
            <ArticleCard item={item} key={item.id} />
          ))}
        </div>
      </section>

      <section className="section-shell faq-section">
        <div className="section-heading reveal-card">
          <h2>常见问题</h2>
        </div>
        <div className="faq-grid">
          {faqItems.map((item) => (
            <details className="faq-card" key={item.id || item.question}>
              <summary>{item.question}</summary>
              <p>{item.answer}</p>
            </details>
          ))}
        </div>
      </section>

      <ContactSection site={data.site} sourcePath="官网首页" />
    </main>
  )
}

export function PhoneLinks({ phone }: { phone: string }) {
  return [...new Set(phone.split('/').map(number => number.trim()).filter(Boolean))].map((number, index) => (
    <Fragment key={number}>{index > 0 && ' / '}<a href={`tel:${number.replace(/\s/g, '')}`}>{number}</a></Fragment>
  ))
}

function ContactSection({ site, sourcePath }: { site: SiteConfig; sourcePath: string }) {
  const emptyLead = { name: '', phone: '', company: '', message: '', sourcePath }
  const [lead, setLead] = useState<Lead>(emptyLead)
  const [message, setMessage] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitting(true)
    setMessage('')
    try {
      await api.public.lead(lead)
      setMessage('提交成功，我们会尽快安排顾问联系您。')
      setLead(emptyLead)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : '提交失败，请稍后再试')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section id="contact" className="contact-band">
      <div className="section-shell contact-section">
        <div className="contact-copy">
          <h2>预约产品演示</h2>
          <p>告诉我们你正在评估的业务场景或部署方式，我们会结合你的需求安排演示。</p>
          <ul>
            {site.company && <li>公司名称：{site.company}</li>}
            {site.phone && <li>联系电话：<PhoneLinks phone={site.phone} /></li>}
            {site.email && <li>联系邮箱：<a href={`mailto:${site.email}`}>{site.email}</a></li>}
            {site.address && <li>服务地址：{site.address}</li>}
          </ul>
        </div>
        <form className="lead-form reveal-card" onSubmit={submit}>
          <label>
            姓名
            <input value={lead.name} onChange={(event) => setLead({ ...lead, name: event.target.value })} required autoComplete="name" placeholder="请输入姓名" />
          </label>
          <label>
            联系电话
            <input value={lead.phone} onChange={(event) => setLead({ ...lead, phone: event.target.value })} required type="tel" autoComplete="tel" placeholder="请输入联系电话" />
          </label>
          <label>
            公司名称
            <input value={lead.company} onChange={(event) => setLead({ ...lead, company: event.target.value })} autoComplete="organization" placeholder="请输入公司名称" />
          </label>
          <label>
            需求说明
            <textarea value={lead.message} onChange={(event) => setLead({ ...lead, message: event.target.value })} placeholder="请描述您当前的管理场景、部署要求或升级需求" />
          </label>
          <button className="primary-action" disabled={submitting}>{submitting ? '正在提交' : '预约专属演示'}</button>
          <p className="form-message" role="status">{message}</p>
        </form>
      </div>
    </section>
  )
}

function ArticleCard({ item }: { item: ContentItem }) {
  return (
    <article className="article-card reveal-card">
      <div className="article-cover">{item.category}</div>
      <h3>{item.title}</h3>
      <p>{item.summary}</p>
      <div className="tag-row">
        {item.tags.slice(0, 3).map((tag) => <span key={tag}>{tag}</span>)}
      </div>
    </article>
  )
}

export function GenericPage({ kind = 'product', title, blocks, items = [], faqs = [], contact, updates }: GenericPageProps) {
  const pageKind = updates ? undefined : kind
  const visibleBlocks = blocks.filter((block) => block.visible)
  const intro = visibleBlocks[0]
  const topFAQs = (pageKind === 'resources' ? faqs.filter((item) => item.status !== 'draft') : []).slice(0, 6)
  const defaultIntro: Record<NonNullable<GenericPageProps['kind']>, string> = {
    product: '从客户经营到合同财务、项目交付与组织协同，逐项了解 DT 如何把分散的业务流程连接到统一管理平台。',
    solutions: '围绕制造、销售增长与项目交付等实际业务场景，了解管理流程如何串联、关键数据如何协同，以及系统如何支持持续运营。',
    cases: '通过公开的业务实践，了解企业如何梳理管理痛点、组合产品能力并推进业务协同。案例仅按已公开内容呈现，不推测企业名称与未公开成效。',
    news: '查看产品能力更新、企业管理实践与行业观点，持续了解 DT 产品演进和企业数字化管理方法。',
    resources: '获取产品手册、选型资料与部署相关内容。每项资料会说明内容范围和获取方式；需登记的资料可联系团队申请。'
  }
  return (
    <main id="main-content" className={`public-site public-inner-page content-page page-${updates ? 'updates' : kind}`} tabIndex={-1}>
      <section className={`inner-opening inner-opening-${kind}`}>
        <div className="section-shell">
          <h1>{title}</h1>
          <p>{intro?.content || (pageKind ? defaultIntro[pageKind] : '查看已发布版本、更新说明与可用升级包。')}</p>
          {pageKind === 'product' && <a className="primary-action" href="/contact">预约产品演示 <i className="site-arrow" aria-hidden="true" /></a>}
          {(pageKind === 'solutions' || pageKind === 'cases') && <a className="secondary-action" href="/contact">沟通业务场景</a>}
          {pageKind === 'resources' && <a className="secondary-action" href="#resource-library">浏览资料与常见问题</a>}
          {updates && <p>在线升级请在已部署的 DT 系统内发起；下方提供发布记录与可用的更新包。</p>}
        </div>
      </section>

      {visibleBlocks.filter((block) => block !== intro && block.title !== title).map((block) => (
        <section className="section-shell" key={block.id}>
          <div className="content-band reveal-card">
            <h2>{block.title}</h2>
            <p>{block.subtitle || block.content}</p>
          </div>
        </section>
      ))}

      {contact && <ContactSection site={contact} sourcePath="/contact" />}

      {items.length ? (
        <section id={pageKind === 'resources' ? 'resource-library' : undefined} className={`section-shell generic-grid-section listing-${pageKind || 'updates'}`} aria-label={`${title}内容`}>
          {pageKind === 'product' && <header className="listing-heading"><h2>业务全链路<br/>在同一平台协同</h2><p>从客户经营到财务履约、项目执行、知识协同与管理分析。按业务流程查看系统中的实际工作界面与模块职责。</p></header>}
          {pageKind === 'solutions' && <header className="listing-heading"><h2>按业务类型选择建设路径</h2><p>从企业当前流程与管理重点出发，逐步连接订单、交付、财务与组织协同。</p></header>}
          {pageKind === 'cases' && <header className="listing-heading"><h2>业务实践，呈现实际落地过程</h2><p>根据已公开的背景与实践内容展示，不以推测的企业资料和效果数据替代事实。</p></header>}
          {pageKind === 'news' && <header className="listing-heading"><h2>产品更新与企业管理观察</h2><p>查看产品能力演进、流程建设经验与经营管理实践。</p></header>}
          {pageKind === 'resources' && <header className="listing-heading"><h2>为选型与部署提供实用资料</h2><p>浏览现有产品手册、选型资料和常见问题。</p></header>}
          <div className={`generic-grid${updates ? ' release-grid' : ''}`}>
            {items.map((item, index) => {
              const isResource = 'needLead' in item
              const slug = 'slug' in item ? item.slug : undefined
              const gallery = slug && pageKind === 'product' && Object.hasOwn(productGallery, slug) ? productGallery[slug] : undefined
              const shots = pageKind && pageKind !== 'product' ? contentShots[pageKind] : undefined
              const shot = slug && shots && Object.hasOwn(shots, slug) ? shots[slug] : undefined
              const workflow = gallery && slug ? moduleWorkflows[slug] : undefined
              const publishedAt = 'publishedAt' in item ? item.publishedAt : ''
              return <article id={pageKind === 'product' && slug ? `module-${slug}` : undefined} className={`generic-card reveal-card content-entry entry-${pageKind || 'updates'}${gallery || shot ? ' has-visual' : ''}${index % 2 ? ' is-reverse' : ''}`} key={`${item.id}-${item.title}`}>
                <div className="entry-copy">
                  {pageKind !== 'product' && <div className="generic-card-top">
                    {!('version' in item) && <span className="entry-category">{'category' in item ? item.category : ''}</span>}
                    {'version' in item ? <b className="version-pill">{item.version}</b> : null}
                  </div>}
                  {pageKind === 'product' ? <h2>{item.title}</h2> : <h3>{item.title}</h3>}
                  <p className={pageKind === 'news' ? 'entry-deck' : undefined}>{item.summary}</p>
                  {pageKind === 'product' && 'detail' in item && <div className="entry-detail">
                    <p>{item.detail}</p>
                    {workflow && <p>{workflow}</p>}
                    <p className="entry-label">核心功能</p>
                    <ul className="module-feature-list">{item.highlights.map((feature) => <li key={feature}>{feature}</li>)}</ul>
                  </div>}
                  {pageKind === 'solutions' && 'body' in item && <section className="entry-detail"><h4>方案路径</h4><p>{item.body}</p><h4>涉及能力</h4></section>}
                  {pageKind === 'cases' && 'body' in item && <section className="entry-detail"><h4>业务背景与落地实践</h4><p>{item.body}</p></section>}
                  {pageKind === 'news' && 'body' in item && <section className="entry-detail news-body"><p>{item.body}</p></section>}
                  <div className="meta-stack">
                    {'category' in item && item.category ? <span>内容分类：{item.category}</span> : null}
                    {publishedAt && pageKind !== 'product' ? <time dateTime={publishedAt}>{pageKind === 'news' ? '发布日期' : '发布时间'}：{publishedAt.slice(0, 10)}</time> : null}
                    {'target' in item && item.target ? <span>目标环境：{item.target}</span> : null}
                    {'channel' in item && item.channel ? <span>发布渠道：{item.channel}</span> : null}
                    {'platform' in item && item.platform ? <span>平台标识：{item.platform}</span> : null}
                    {'build' in item && item.build ? <span>构建号：{item.build}</span> : null}
                    {'minSupportedVersion' in item && item.minSupportedVersion ? <span>最低可升级版本：{item.minSupportedVersion}</span> : null}
                  </div>
                  {pageKind !== 'product' && ('highlights' in item ? (
                    <div className="tag-row">{item.highlights.slice(0, 3).map((tag) => <span key={tag}>{tag}</span>)}</div>
                  ) : 'tags' in item ? (
                    <div className="tag-row">{(item.tags || []).slice(0, 3).map((tag) => <span key={tag}>{tag}</span>)}</div>
                  ) : null)}
                  {'releaseNotesMarkdown' in item && item.releaseNotesMarkdown ? <p className="item-note">{item.releaseNotesMarkdown.split('\n')[0].replace(/^- /, '')}</p> : null}
                  {'packageUrl' in item && (item.packageUrl ? <a className="primary-action" href={item.packageUrl}>获取更新包 <i className="site-arrow down" aria-hidden="true" /></a> : <span className="package-unavailable">暂未提供更新包</span>)}
                  {pageKind === 'resources' && isResource && item.link ? <a className="text-link" href={item.link}>{item.needLead ? '咨询获取资料' : '查看资料'} <i className="site-arrow" aria-hidden="true" /></a> : null}
                  {pageKind === 'resources' && isResource && !item.link ? <a className="text-link" href="/contact">{item.needLead ? '咨询获取资料' : '咨询了解资料'} <i className="site-arrow" aria-hidden="true" /></a> : null}
                </div>
                {gallery && <ProductVisual shots={gallery} title={item.title} />}
                {shot && <ProductVisual shots={[shot]} title={item.title} />}
              </article>
            })}
          </div>
        </section>
      ) : updates ? <section className="section-shell"><p>暂无已发布版本。</p></section> : null}

      {topFAQs.length ? (
        <section className="section-shell faq-section">
          <div className="section-heading reveal-card">
            <h2>常见问题</h2>
          </div>
          <div className="faq-grid">
            {topFAQs.map((item) => (
              <details className="faq-card" key={item.id || item.question}>
                <summary>{item.question}</summary>
                <p>{item.answer}</p>
              </details>
            ))}
          </div>
        </section>
      ) : null}
    </main>
  )
}

function ProductVisual({ shots, title }: { shots: ProductShot[]; title: string }) {
  const [active, setActive] = useState(0)
  const current = shots[active] || shots[0]
  const imageUrl = `/product-shots/${current}.png`
  return (
    <figure className="content-visual" aria-label={`${title}产品界面`}>
      <img className="visual-image" data-testid="product-screenshot" src={imageUrl} alt={`DT ${shotLabels[current]}（演示数据）`} width={1360} height={775} loading="lazy" />
      <figcaption className="visual-caption">
        <span>{shotLabels[current]}</span>
        <span>演示数据 <a href={imageUrl} aria-label={`查看${shotLabels[current]}原图`} target="_blank" rel="noreferrer">查看原图</a></span>
        {shots.length > 1 && <div className="visual-gallery" role="group" aria-label={`${title}界面图集`}>
          {shots.map((shot, index) => (
            <button key={shot} type="button" aria-pressed={active === index} onClick={() => setActive(index)}>
              {shotLabels[shot]}
            </button>
          ))}
        </div>}
      </figcaption>
    </figure>
  )
}
