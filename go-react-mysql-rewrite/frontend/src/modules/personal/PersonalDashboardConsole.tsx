import { useCallback, useEffect, useState } from "react";
import { BookOpen, CalendarDays, CheckCircle2, CircleAlert, ClipboardList, Clock3, FileText, Plus, RefreshCw, Users } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type DashboardData = {
  stats: { total_tasks: number; pending_tasks: number; completed_tasks: number; total_notes: number };
  today_records: Array<{ id: number; title: string; content: string; start_time: string }>;
  pending_tasks: Array<{ id: number; title: string; description: string; priority: number; status: string; due_date?: string | null }>;
  recent_notes: Array<{ id: number; title: string; content: string; category: string; is_important: boolean }>;
};

const emptyData: DashboardData = { stats: { total_tasks: 0, pending_tasks: 0, completed_tasks: 0, total_notes: 0 }, today_records: [], pending_tasks: [], recent_notes: [] };
const noteCategories: Record<string, string> = { work: "工作笔记", study: "学习笔记", meeting: "会议纪要", idea: "想法记录", other: "其他" };

export function PersonalDashboardConsole() {
  const [data, setData] = useState<DashboardData>(emptyData);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const response = await api<LegacyResponse<DashboardData>>("/personal/");
      if (response.code !== 0) throw new Error(response.msg ?? "个人办公首页加载失败");
      setData(response.data ?? emptyData);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "个人办公首页加载失败");
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const stats = [
    ["总任务数", data.stats.total_tasks, ClipboardList, "#2c6e63"],
    ["待办任务", data.stats.pending_tasks, Clock3, "#9b651c"],
    ["已完成任务", data.stats.completed_tasks, CheckCircle2, "#397229"],
    ["笔记数量", data.stats.total_notes, BookOpen, "#9b4c38"],
  ] as const;
  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">个人办公</p><h1 className="page-title">我的工作台</h1><span className="resource-count">今日安排与工作沉淀</span></div><button type="button" className="icon-button" title="刷新工作台" aria-label="刷新工作台" onClick={() => void load()}><RefreshCw size={17} /></button></div>
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <section className="status-grid" aria-label="个人工作统计">{stats.map(([label, value, Icon, color]) => <div className="status-card" key={label}><Icon size={18} color={color} /><strong style={{ display: "block", marginTop: 18, fontSize: 28, lineHeight: 1 }}>{value}</strong><p style={{ marginTop: 8 }}>{label}</p></div>)}</section>
    <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 16, marginTop: 18 }}>
      <Panel title="今日工作记录" href="#work-records" action="查看记录"><div style={{ display: "grid", gap: 10 }}>{data.today_records.length ? data.today_records.map((item) => <div key={item.id} style={{ borderLeft: "3px solid #2c6e63", paddingLeft: 11 }}><strong>{item.start_time} · {item.title}</strong><small style={{ display: "block", marginTop: 4, color: "var(--muted)" }}>{item.content || "暂无工作说明"}</small></div>) : <Empty label={loading ? "正在加载..." : "今日暂无工作记录"} />}</div></Panel>
      <Panel title="待办任务" href="#personal-tasks" action="查看任务"><div style={{ display: "grid", gap: 10 }}>{data.pending_tasks.length ? data.pending_tasks.map((item) => <div key={item.id} style={{ display: "flex", justifyContent: "space-between", gap: 12, borderBottom: "1px solid #e8ece9", paddingBottom: 10 }}><div><strong>{item.title}</strong><small style={{ display: "block", marginTop: 4, color: "var(--muted)" }}>{item.description || "无任务说明"}</small></div><div style={{ color: item.priority >= 4 ? "var(--danger)" : "#9b651c", fontSize: 12, whiteSpace: "nowrap" }}>{item.priority >= 4 ? "紧急" : item.priority === 3 ? "高" : ""}{item.due_date ? <small style={{ display: "block", color: "var(--muted)", marginTop: 5 }}>{formatDate(item.due_date)}</small> : null}</div></div>) : <Empty label={loading ? "正在加载..." : "暂无待办任务"} />}</div></Panel>
    </section>
    <section className="data-frame" style={{ minHeight: "auto", marginTop: 18 }}><div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "14px 16px", borderBottom: "1px solid #e8ece9" }}><div><p className="eyebrow" style={{ marginBottom: 4 }}>知识沉淀</p><strong>最近笔记</strong></div><a className="secondary-command" href="#personal-notes">查看笔记</a></div><div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 0 }}>{data.recent_notes.length ? data.recent_notes.map((item) => <article key={item.id} style={{ padding: 16, borderRight: "1px solid #e8ece9", borderBottom: "1px solid #e8ece9" }}><div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}><strong>{item.title}</strong>{item.is_important ? <span className="task-priority priority-4">重要</span> : null}</div><p style={{ margin: "8px 0 12px", color: "var(--muted)", fontSize: 13, lineHeight: 1.6 }}>{item.content || "暂无笔记内容"}</p><small className="note-category">{noteCategories[item.category] ?? item.category}</small></article>) : <Empty label={loading ? "正在加载..." : "暂无笔记"} />}</div></section>
    <nav aria-label="快捷操作" style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 18 }}><QuickLink href="#work-calendar" icon={<CalendarDays size={16} />} label="工作日历" /><QuickLink href="#personal-tasks" icon={<Plus size={16} />} label="新增任务" /><QuickLink href="#personal-notes" icon={<FileText size={16} />} label="写笔记" /><QuickLink href="#work-records" icon={<Clock3 size={16} />} label="工作记录" /><QuickLink href="#work-reports" icon={<ClipboardList size={16} />} label="工作汇报" /><QuickLink href="#personal-contacts" icon={<Users size={16} />} label="添加联系人" /></nav>
  </div>;
}

function Panel({ title, href, action, children }: { title: string; href: string; action: string; children: React.ReactNode }) { return <section className="data-frame" style={{ minHeight: "230px", padding: 16 }}><div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 16 }}><strong>{title}</strong><a className="secondary-command" href={href}>{action}</a></div>{children}</section>; }
function Empty({ label }: { label: string }) { return <p style={{ color: "var(--muted)", margin: "22px 0", textAlign: "center" }}>{label}</p>; }
function QuickLink({ href, icon, label }: { href: string; icon: React.ReactNode; label: string }) { return <a className="secondary-command" href={href} style={{ display: "inline-flex", alignItems: "center", gap: 7, textDecoration: "none" }}>{icon}{label}</a>; }
function formatDate(value: string) { return value.replace("T", " ").slice(5, 16); }
