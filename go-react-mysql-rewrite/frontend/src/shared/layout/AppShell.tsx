import type { ReactNode } from "react";
import { Boxes, Gauge, Settings, Users } from "lucide-react";

interface AppShellProps {
  children: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  return (
    <div className="app-shell">
      <aside className="app-sidebar">
        <div className="app-brand">
          <Boxes size={20} aria-hidden="true" />
          <span>DT智能管理</span>
        </div>
        <nav className="app-nav" aria-label="主导航">
          <button type="button" aria-current="page" title="首页">
            <Gauge size={16} aria-hidden="true" />
            首页
          </button>
          <button type="button" title="用户与权限">
            <Users size={16} aria-hidden="true" />
            用户与权限
          </button>
          <button type="button" title="系统管理">
            <Settings size={16} aria-hidden="true" />
            系统管理
          </button>
        </nav>
      </aside>
      <main className="app-main">
        <header className="app-topbar">
          <strong>Go + React + MySQL 重构控制台</strong>
          <span>Bootstrap</span>
        </header>
        <section className="app-content">{children}</section>
      </main>
    </div>
  );
}

