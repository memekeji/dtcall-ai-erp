import { useCallback, useEffect, useState } from "react";
import { Bell, CircleAlert, Newspaper, Pin, RefreshCw, Search } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Mode = "notice" | "news";
type Notice = { id: number; title: string; content: string; notice_type: string; is_top: boolean; is_published: boolean; publish_time: string; expire_time?: string; author_name: string };
const types = [["system", "系统公告"], ["company", "公司新闻"], ["urgent", "紧急通知"]] as const;

export function PersonalNoticesConsole({ mode }: { mode: Mode }) {
  const news = mode === "news";
  const title = news ? "公司新闻" : "公告通知";
  const [items, setItems] = useState<Notice[]>([]);
  const [count, setCount] = useState(0);
  const [search, setSearch] = useState("");
  const [noticeType, setNoticeType] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = new URLSearchParams({ page: "1", limit: "50" });
      if (search) params.set("search", search);
      if (!news && noticeType) params.set("notice_type", noticeType);
      const response = await api<LegacyResponse<Notice[]>>(`/personal/${news ? "news" : "notice"}/?${params}`);
      if (response.code !== 0) throw new Error(response.msg ?? `${title}数据加载失败`);
      setItems(response.data ?? []); setCount(response.count ?? 0);
    } catch (cause) { setError(cause instanceof Error ? cause.message : `${title}数据加载失败`); }
    finally { setLoading(false); }
  }, [news, noticeType, search, title]);
  useEffect(() => { void load(); }, [load]);
  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">个人办公</p><h1 className="page-title">{title}</h1><span className="resource-count">当前 {count} 条</span></div>{news ? <Newspaper size={28} aria-hidden="true" /> : <Bell size={28} aria-hidden="true" />}</div>
    <div className="tool-row"><label className="search-field"><Search size={16} aria-hidden="true" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={`搜索${news ? "新闻" : "公告"}标题或内容`} /></label>{!news ? <label className="status-select"><span className="sr-only">公告类型</span><select aria-label="公告类型" value={noticeType} onChange={(event) => setNoticeType(event.target.value)}><option value="">全部类型</option>{types.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label> : null}<button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button></div>
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="notice-list">{items.length ? items.map((item) => <article className="notice-item" key={item.id}><header><div><h2>{item.title}{item.is_top ? <span className="notice-top"><Pin size={13} aria-hidden="true" />置顶</span> : null}</h2><span className="notice-type">{typeLabel(item.notice_type)}</span></div><time>{formatDate(item.publish_time)}</time></header><p>{item.content}</p><footer>发布人：{item.author_name || "-"}{item.expire_time ? ` · 有效期至 ${formatDate(item.expire_time)}` : ""}</footer></article>) : <div className="empty-state">{loading ? "正在加载..." : `暂无${title}`}</div>}</div>
  </div>;
}
function typeLabel(value: string) { return types.find(([key]) => key === value)?.[1] ?? "通知公告"; }
function formatDate(value: string) { return value ? value.replace("T", " ").slice(0, 16) : "-"; }
