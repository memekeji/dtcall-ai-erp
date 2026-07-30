import { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarDays, ChevronLeft, ChevronRight, CircleAlert, RefreshCw } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type RecordItem = { id: number; title: string; work_date: string; start_time: string; end_time: string; duration: number; progress: number };
const weekdays = ["日", "一", "二", "三", "四", "五", "六"];

export function WorkCalendarConsole({ initialDate }: { initialDate?: Date }) {
  const [month, setMonth] = useState(() => monthStart(initialDate ?? new Date()));
  const [items, setItems] = useState<RecordItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const response = await api<LegacyResponse<RecordItem[]>>(`/personal/workcalendar/?year=${month.getFullYear()}&month=${month.getMonth() + 1}`);
      if (response.code !== 0) throw new Error(response.msg ?? "工作日历加载失败");
      setItems(response.data ?? []);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "工作日历加载失败"); }
    finally { setLoading(false); }
  }, [month]);
  useEffect(() => { void load(); }, [load]);
  const recordsByDate = useMemo(() => items.reduce<Record<string, RecordItem[]>>((result, item) => { (result[item.work_date] ??= []).push(item); return result; }, {}), [items]);
  const days = useMemo(() => buildCalendar(month), [month]);
  const totalHours = items.reduce((sum, item) => sum + item.duration, 0);
  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">个人办公</p><h1 className="page-title">工作日历</h1><span className="resource-count">本月 {items.length} 条记录 · {totalHours.toFixed(1)} 小时</span></div><button type="button" className="icon-button" title="刷新日历" aria-label="刷新日历" onClick={() => void load()}><RefreshCw size={17} /></button></div>
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <section className="data-frame" style={{ minHeight: "auto", padding: 16 }} aria-label="月度工作日历"><div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 16 }}><button type="button" className="icon-button" title="上月" aria-label="上月" onClick={() => setMonth((value) => new Date(value.getFullYear(), value.getMonth() - 1, 1))}><ChevronLeft size={18} /></button><div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700 }}><CalendarDays size={18} color="var(--accent)" />{month.getFullYear()} 年 {month.getMonth() + 1} 月</div><button type="button" className="icon-button" title="下月" aria-label="下月" onClick={() => setMonth((value) => new Date(value.getFullYear(), value.getMonth() + 1, 1))}><ChevronRight size={18} /></button></div><div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(106px, 1fr))", minWidth: 742 }}>{weekdays.map((weekday) => <div key={weekday} style={{ padding: "8px 10px", color: "var(--muted)", fontSize: 12, fontWeight: 700, textAlign: "center", borderBottom: "1px solid #e8ece9" }}>周{weekday}</div>)}{days.map((day) => <CalendarCell key={day.key} day={day} records={recordsByDate[day.key] ?? []} />)}</div>{loading ? <p style={{ color: "var(--muted)", textAlign: "center", margin: "14px 0 0" }}>正在加载日历...</p> : null}</section>
  </div>;
}

function CalendarCell({ day, records }: { day: { key: string; date: Date; inMonth: boolean }; records: RecordItem[] }) { const isToday = day.key === toDateKey(new Date()); return <div style={{ minHeight: 106, padding: 9, borderRight: "1px solid #e8ece9", borderBottom: "1px solid #e8ece9", background: day.inMonth ? "#fff" : "#f7faf8", opacity: day.inMonth ? 1 : 0.55 }}><div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 7 }}><strong style={{ color: isToday ? "var(--accent)" : "inherit" }}>{day.date.getDate()}</strong>{records.length ? <small style={{ color: "var(--muted)" }}>{records.reduce((sum, item) => sum + item.duration, 0)}h</small> : null}</div><div style={{ display: "grid", gap: 4 }}>{records.slice(0, 3).map((record) => <div key={record.id} title={`${record.start_time} - ${record.end_time} · ${record.title}`} style={{ borderLeft: "2px solid #2c6e63", background: "#eef7f3", color: "#24594f", fontSize: 11, lineHeight: 1.35, padding: "3px 5px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{record.start_time} {record.title}</div>)}{records.length > 3 ? <small style={{ color: "var(--muted)" }}>另有 {records.length - 3} 条</small> : null}</div></div>; }
function monthStart(value: Date) { return new Date(value.getFullYear(), value.getMonth(), 1); }
function toDateKey(value: Date) { return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`; }
function buildCalendar(month: Date) { const start = new Date(month.getFullYear(), month.getMonth(), 1 - month.getDay()); return Array.from({ length: 42 }, (_, index) => { const date = new Date(start.getFullYear(), start.getMonth(), start.getDate() + index); return { date, key: toDateKey(date), inMonth: date.getMonth() === month.getMonth() }; }); }
