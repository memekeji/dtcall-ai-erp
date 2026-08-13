import type { ReactNode } from "react";
import { ArrowLeftRight, BadgeCheck, Bell, Bot, Boxes, BriefcaseBusiness, Building2, CalendarDays, CircleAlert, ClipboardCheck, ContactRound, Database, Factory, FileText, Gauge, ListChecks, Mail, Newspaper, NotebookPen, RefreshCw, ShieldCheck, Tags, Truck, UserRoundCheck, Users, Workflow } from "lucide-react";

export type AppPage = "home" | "employee" | "department" | "position" | "role" | "storage" | "service-config" | "backups" | "system-tasks" | "update-center" | "disk" | "enterprise" | "personal-dashboard" | "work-calendar" | "messages" | "tasks" | "projects" | "contracts" | "purchase-contracts" | "finance" | "invoice-requests" | "ai" | "production-process-routes" | "production-plans" | "production-tasks" | "production-procedures" | "production-equipment" | "production-boms" | "production-quality" | "production-completion" | "production-product-receipts" | "production-statistics" | "production-scheduling" | "production-line-day-plans" | "production-material-requests" | "production-order-changes" | "production-material-confirmations" | "production-data" | "production-data-pipeline" | "production-monitoring" | "production-material-issue" | "production-material-return" | "production-material-scrap" | "inventory-balances" | "inventory-transactions" | "inventory-stockins" | "inventory-stockouts" | "inventory-transfers" | "inventory-stockchecks" | "inventory-purchases" | "inventory-sales" | "inventory-alerts" | "inventory-reports" | "inventory-cost-adjustments" | "inventory-accounting-profile" | "customer-sources" | "customer-grades" | "customer-intents" | "customers" | "crm-leads" | "crm-interactions" | "crm-commercial" | "crm-activity-tasks" | "payroll" | "supply-forecast" | "marketing" | "spider" | "hrbp" | "supply-chain" | "oa-meetings" | "oa-schedules" | "admin-office" | "inventory-categories" | "inventory-warehouses" | "inventory-locations" | "inventory-items" | "approval-types" | "approval-flows" | "approval-requests" | "approval-pending" | "expenses" | "suppliers" | "personal-notes" | "personal-tasks" | "personal-contacts" | "work-records" | "work-reports" | "personal-notices" | "company-news" | "meeting-minutes";

interface AppShellProps {
  children: ReactNode;
  page: AppPage;
  onNavigate: (page: AppPage) => void;
}

const navigation: Array<{ page: AppPage; label: string; icon: typeof Gauge }> = [
  { page: "home", label: "运行总览", icon: Gauge },
  { page: "employee", label: "员工", icon: Users },
  { page: "department", label: "部门", icon: Building2 },
  { page: "position", label: "岗位", icon: BriefcaseBusiness },
  { page: "role", label: "角色与权限", icon: ShieldCheck },
  { page: "storage", label: "存储配置", icon: Database },
  { page: "service-config", label: "服务配置", icon: Database },
  { page: "backups", label: "备份与恢复", icon: Database },
  { page: "system-tasks", label: "定时任务", icon: ListChecks },
  { page: "update-center", label: "版本更新中心", icon: RefreshCw },
  { page: "disk", label: "个人网盘", icon: Database },
  { page: "enterprise", label: "企业信息", icon: Factory },
  { page: "personal-dashboard", label: "我的工作台", icon: Gauge },
  { page: "work-calendar", label: "工作日历", icon: CalendarDays },
  { page: "messages", label: "站内消息", icon: Bell },
  { page: "tasks", label: "任务与工时", icon: ListChecks },
  { page: "projects", label: "项目管理", icon: BriefcaseBusiness },
  { page: "contracts", label: "销售合同", icon: FileText },
  { page: "purchase-contracts", label: "采购合同", icon: FileText },
  { page: "finance", label: "财务单据", icon: FileText },
  { page: "invoice-requests", label: "开票申请", icon: FileText },
  { page: "ai", label: "智能工作台", icon: Bot },
  { page: "production-plans", label: "生产计划", icon: Factory },
  { page: "production-tasks", label: "生产工单", icon: ClipboardCheck },
  { page: "production-procedures", label: "生产工序", icon: Factory },
  { page: "production-equipment", label: "生产设备", icon: Factory },
  { page: "production-boms", label: "BOM 管理", icon: Boxes },
  { page: "production-process-routes", label: "工艺路线", icon: Workflow },
  { page: "production-quality", label: "质量检验", icon: ClipboardCheck },
  { page: "production-completion", label: "完工申报", icon: ClipboardCheck },
  { page: "production-product-receipts", label: "成品入库", icon: Boxes },
  { page: "production-statistics", label: "生产统计", icon: Gauge },
  { page: "production-scheduling", label: "资源排程与交期预测", icon: CalendarDays },
  { page: "production-line-day-plans", label: "生产线日计划", icon: CalendarDays },
  { page: "production-material-requests", label: "领料申请", icon: ClipboardCheck },
  { page: "production-order-changes", label: "生产订单变更", icon: ArrowLeftRight },
  { page: "production-material-confirmations", label: "材料确认与资源消耗", icon: ClipboardCheck },
  { page: "production-data", label: "生产数据与 SOP", icon: Database },
  { page: "production-data-pipeline", label: "生产数据管道", icon: Database },
  { page: "production-monitoring", label: "设备监控与告警", icon: CircleAlert },
  { page: "production-material-issue", label: "生产领料", icon: Truck },
  { page: "production-material-return", label: "生产退料", icon: ArrowLeftRight },
  { page: "production-material-scrap", label: "生产报废", icon: CircleAlert },
  { page: "inventory-balances", label: "库存查询", icon: Boxes },
  { page: "inventory-transactions", label: "库存流水", icon: Boxes },
  { page: "inventory-stockins", label: "入库管理", icon: Truck },
  { page: "inventory-stockouts", label: "出库管理", icon: Truck },
  { page: "inventory-transfers", label: "库存调拨", icon: ArrowLeftRight },
  { page: "inventory-stockchecks", label: "库存盘点", icon: ClipboardCheck },
  { page: "inventory-purchases", label: "采购订单", icon: Truck },
  { page: "inventory-sales", label: "销售订单", icon: Truck },
  { page: "inventory-alerts", label: "库存预警", icon: CircleAlert },
  { page: "inventory-reports", label: "库存报表", icon: Gauge },
  { page: "inventory-cost-adjustments", label: "成本调整", icon: ArrowLeftRight },
  { page: "inventory-accounting-profile", label: "库存会计配置", icon: Gauge },
  { page: "customer-sources", label: "客户来源", icon: ContactRound },
  { page: "customer-grades", label: "客户等级", icon: Tags },
  { page: "customer-intents", label: "客户意向", icon: Tags },
  { page: "customers", label: "客户档案", icon: ContactRound },
  { page: "crm-leads", label: "销售线索", icon: UserRoundCheck },
  { page: "crm-interactions", label: "客户互动", icon: ContactRound },
  { page: "crm-commercial", label: "商机与报价", icon: BriefcaseBusiness },
	{ page: "crm-activity-tasks", label: "活动与任务", icon: ClipboardCheck },
	{ page: "payroll", label: "薪酬管理", icon: BadgeCheck },
	{ page: "supply-forecast", label: "需求预测与备料", icon: Boxes },
	{ page: "marketing", label: "营销工作台", icon: Mail },
	{ page: "spider", label: "企业采集", icon: Database },
	{ page: "hrbp", label: "AI-HRBP", icon: Users },
  { page: "supply-chain", label: "供应链运营", icon: Boxes },
  { page: "oa-meetings", label: "会议管理", icon: CalendarDays },
  { page: "oa-schedules", label: "工作日程", icon: CalendarDays },
  { page: "admin-office", label: "行政办公", icon: Building2 },
  { page: "inventory-categories", label: "库存类别", icon: Boxes },
  { page: "inventory-warehouses", label: "仓库管理", icon: Boxes },
  { page: "inventory-locations", label: "库位管理", icon: Boxes },
  { page: "inventory-items", label: "物料管理", icon: Boxes },
  { page: "approval-types", label: "审批类型", icon: Workflow },
  { page: "approval-flows", label: "审批流程", icon: Workflow },
  { page: "approval-requests", label: "我的审批", icon: ClipboardCheck },
  { page: "approval-pending", label: "待我审批", icon: ClipboardCheck },
  { page: "expenses", label: "报销申请", icon: FileText },
  { page: "suppliers", label: "供应商", icon: ContactRound },
  { page: "personal-notes", label: "个人笔记", icon: NotebookPen },
  { page: "personal-tasks", label: "个人任务", icon: ClipboardCheck },
  { page: "personal-contacts", label: "个人通讯录", icon: ContactRound },
  { page: "work-records", label: "工作记录", icon: Workflow },
  { page: "work-reports", label: "工作汇报", icon: ClipboardCheck },
  { page: "personal-notices", label: "公告通知", icon: Bell },
  { page: "company-news", label: "公司新闻", icon: Newspaper },
  { page: "meeting-minutes", label: "会议纪要", icon: FileText },
];

export function AppShell({ children, page, onNavigate }: AppShellProps) {
  return (
    <div className="app-shell">
      <aside className="app-sidebar">
        <div className="app-brand">
          <Boxes size={20} aria-hidden="true" />
          <span>DT 管理台</span>
        </div>
        <nav className="app-nav" aria-label="主导航">
          {navigation.map(({ page: target, label, icon: Icon }) => (
            <button key={target} type="button" aria-current={page === target ? "page" : undefined} onClick={() => onNavigate(target)} title={label}>
              <Icon size={16} aria-hidden="true" />
              {label}
            </button>
          ))}
        </nav>
      </aside>
      <main className="app-main">
        <header className="app-topbar">
          <strong>{navigation.find((item) => item.page === page)?.label}</strong>
          <span className="environment"><BadgeCheck size={15} aria-hidden="true" /> 重构环境</span>
        </header>
        <section className="app-content">{children}</section>
      </main>
    </div>
  );
}

