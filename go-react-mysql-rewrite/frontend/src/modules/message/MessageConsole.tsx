import { useCallback, useEffect, useState } from "react";
import { Bell, Check, CircleAlert, MailOpen, RefreshCw, Search, Star } from "lucide-react";
import { api } from "../../shared/api/client";

type Category = { id: number; name: string; code: string; type: string; icon: string };
type Sender = { id: number; username: string; name: string; avatar: string };
type Message = {
  id: number;
  title: string;
  content: string;
  priority: number;
  category: Category | null;
  sender: Sender | null;
  is_read: boolean;
  is_starred: boolean;
  created_at: string;
  action_url: string;
};
type ListResponse = { count: number; results: Message[] };
type ReadFilter = "" | "true" | "false";

const categoryTypes = [["announcement", "公告通知"], ["approval", "审批通知"], ["task", "任务通知"], ["system", "系统通知"], ["comment", "评论回复"]] as const;
const priorities = ["", "低", "普通", "高", "紧急"];

export function MessageConsole() {
  const [items, setItems] = useState<Message[]>([]);
  const [count, setCount] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [search, setSearch] = useState("");
  const [categoryType, setCategoryType] = useState("");
  const [readState, setReadState] = useState<ReadFilter>("");
  const [starred, setStarred] = useState<ReadFilter>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (categoryType) params.set("category_type", categoryType);
    if (readState) params.set("is_read", readState);
    if (starred) params.set("is_starred", starred);
    try {
      const query = params.size ? `?${params}` : "";
      const [list, unread] = await Promise.all([
        api<ListResponse>(`/message/messages/${query}`),
        api<{ unread_count: number }>("/message/unread-count/"),
      ]);
      setItems(list.results ?? []);
      setCount(list.count ?? 0);
      setUnreadCount(unread.unread_count ?? 0);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "消息数据加载失败");
    } finally {
      setLoading(false);
    }
  }, [categoryType, readState, search, starred]);

  useEffect(() => { void load(); }, [load]);

  async function markRead(item: Message) {
    if (item.is_read) return;
    try {
      await api<{ status: string }>(`/message/messages/${item.id}/read/`, { method: "POST" });
      setItems((current) => current.map((message) => message.id === item.id ? { ...message, is_read: true } : message));
      setUnreadCount((current) => Math.max(0, current - 1));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "消息标记失败");
    }
  }

  return <div className="resource-page">
    <div className="resource-heading">
      <div><p className="eyebrow">消息中心</p><h1 className="page-title">站内消息</h1><span className="resource-count">当前 {count} 条</span></div>
      <span className="status-badge"><Bell size={15} aria-hidden="true" />未读 {unreadCount} 条</span>
    </div>
    <div className="tool-row">
      <label className="search-field"><Search size={16} aria-hidden="true" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索标题或内容" /></label>
      <label className="status-select"><span className="sr-only">消息分类</span><select aria-label="消息分类" value={categoryType} onChange={(event) => setCategoryType(event.target.value)}><option value="">全部分类</option>{categoryTypes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="status-select"><span className="sr-only">阅读状态</span><select aria-label="阅读状态" value={readState} onChange={(event) => setReadState(event.target.value as ReadFilter)}><option value="">全部状态</option><option value="false">未读</option><option value="true">已读</option></select></label>
      <label className="status-select"><span className="sr-only">标星状态</span><select aria-label="标星状态" value={starred} onChange={(event) => setStarred(event.target.value as ReadFilter)}><option value="">全部标记</option><option value="true">已标星</option><option value="false">未标星</option></select></label>
      <button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button>
    </div>
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="data-frame"><table><thead><tr><th>消息标题</th><th>分类</th><th>优先级</th><th>发送人</th><th>发送时间</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>
      {items.length ? items.map((item) => <tr key={item.id} className={item.is_read ? "" : "message-unread"}>
        <td><strong>{item.title}</strong><small className="truncate-cell">{item.content}</small></td>
        <td>{item.category?.name ?? "系统消息"}</td>
        <td><span className={`message-priority priority-${item.priority}`}>{priorities[item.priority] ?? "普通"}</span></td>
        <td>{item.sender?.name || item.sender?.username || "系统"}</td><td>{formatDate(item.created_at)}</td>
        <td><span className={item.is_read ? "status-badge" : "status-badge warning"}>{item.is_read ? "已读" : "未读"}</span>{item.is_starred ? <Star className="message-star" size={16} fill="currentColor" aria-label="已标星" /> : null}</td>
        <td className="table-actions">{item.is_read ? <Check size={17} aria-label="已读" /> : <button type="button" className="table-icon" title="标为已读" onClick={() => void markRead(item)}><MailOpen size={16} aria-hidden="true" /></button>}</td>
      </tr>) : <tr><td className="empty-cell" colSpan={7}>{loading ? "正在加载..." : "暂无消息"}</td></tr>}
    </tbody></table></div>
  </div>;
}

function formatDate(value: string) { return value ? value.replace("T", " ").slice(0, 16) : "-"; }
