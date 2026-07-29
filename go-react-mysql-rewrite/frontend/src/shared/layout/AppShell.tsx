import type { ReactNode } from "react";
import { BadgeCheck, Bell, Boxes, BriefcaseBusiness, Building2, ClipboardCheck, ContactRound, Database, Factory, FileText, Gauge, Newspaper, NotebookPen, ShieldCheck, Users, Workflow } from "lucide-react";

export type AppPage = "home" | "employee" | "department" | "position" | "role" | "storage" | "enterprise" | "personal-notes" | "personal-tasks" | "personal-contacts" | "work-records" | "work-reports" | "personal-notices" | "company-news" | "meeting-minutes";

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
  { page: "enterprise", label: "企业信息", icon: Factory },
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

