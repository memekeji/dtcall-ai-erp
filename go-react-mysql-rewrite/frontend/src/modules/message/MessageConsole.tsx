import { useCallback, useEffect, useState } from "react";
import { Bell, Check, CircleAlert, MailOpen, RefreshCw, Search, Star } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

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
type Conversation = { id: number; conversation_type: "direct" | "group"; name: string; member_count: number; unread_count: number; last_message_at?: string };
type ConversationAttachment = { file_name?: string; file_url?: string; file_size?: number; content_type?: string };
type ConversationMessage = { id: number; conversation: number; content: string; message_type: string; sender: Sender | null; created_at?: string; metadata?: ConversationAttachment };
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
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationID, setActiveConversationID] = useState<number | null>(null);
  const [conversationMessages, setConversationMessages] = useState<ConversationMessage[]>([]);
  const [conversationContent, setConversationContent] = useState("");
  const [conversationType, setConversationType] = useState<"direct" | "group">("direct");
  const [conversationName, setConversationName] = useState("");
  const [memberIDs, setMemberIDs] = useState("");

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
      const [list, unread, conversationResponse] = await Promise.all([
        api<ListResponse>(`/message/messages/${query}`),
        api<{ unread_count: number }>("/message/unread-count/"),
        api<LegacyResponse<Conversation[]>>("/message/conversations/"),
      ]);
      setItems(list.results ?? []);
      setCount(list.count ?? 0);
      setUnreadCount(unread.unread_count ?? 0);
	  if (conversationResponse.code === 0) setConversations(conversationResponse.data ?? []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "消息数据加载失败");
    } finally {
      setLoading(false);
    }
  }, [categoryType, readState, search, starred]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!activeConversationID) return;
    const loadConversation = async () => {
      try {
        const response = await api<LegacyResponse<ConversationMessage[]>>(`/message/conversations/${activeConversationID}/messages/`);
        if (response.code !== 0) throw new Error("会话消息加载失败");
        setConversationMessages(response.data ?? []);
        await api<LegacyResponse<{ read_count: number }>>(`/message/conversations/${activeConversationID}/read/`, { method: "POST" });
        setConversations((current) => current.map((item) => item.id === activeConversationID ? { ...item, unread_count: 0 } : item));
      } catch (cause) { setError(cause instanceof Error ? cause.message : "会话消息加载失败"); }
    };
    void loadConversation();
  }, [activeConversationID]);

  useEffect(() => {
    if (!activeConversationID || typeof EventSource === "undefined") return;
    const stream = new EventSource(`/message/conversations/${activeConversationID}/stream/`);
    stream.addEventListener("conversation.message", (event) => {
      try {
        const message = JSON.parse((event as MessageEvent<string>).data) as ConversationMessage;
        if (message.conversation !== activeConversationID) return;
        setConversationMessages((current) => upsert(current, message, (item) => item.id));
        setConversations((current) => current.map((item) => item.id === activeConversationID ? { ...item, unread_count: 0 } : item));
        void api<LegacyResponse<{ read_count: number }>>(`/message/conversations/${activeConversationID}/read/`, { method: "POST" }).catch(() => undefined);
      } catch {
        // Ignore malformed events and keep the active conversation usable.
      }
    });
    return () => stream.close();
  }, [activeConversationID]);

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

  async function createConversation() {
    const members = memberIDs.split(",").map((value) => Number(value.trim())).filter((value) => Number.isInteger(value) && value > 0);
    if (!members.length || (conversationType === "group" && !conversationName.trim())) { setError("请填写会话成员，群聊还需填写名称"); return; }
    try {
      const response = await api<LegacyResponse<Conversation>>("/message/conversations/", { method: "POST", body: JSON.stringify({ conversation_type: conversationType, name: conversationName.trim(), member_ids: members }) });
      if (response.code !== 0 || !response.data) throw new Error("创建会话失败");
      setConversations((current) => upsert(current, response.data!, (item) => item.id));
      setActiveConversationID(response.data.id); setConversationName(""); setMemberIDs("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "创建会话失败"); }
  }

  async function sendConversationMessage() {
    if (!activeConversationID || !conversationContent.trim()) return;
    try {
      const response = await api<LegacyResponse<ConversationMessage>>(`/message/conversations/${activeConversationID}/messages/`, { method: "POST", body: JSON.stringify({ content: conversationContent.trim(), message_type: "text" }) });
      if (response.code !== 0 || !response.data) throw new Error("发送消息失败");
      setConversationMessages((current) => upsert(current, response.data!, (item) => item.id)); setConversationContent("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "发送消息失败"); }
  }

  async function uploadConversationAttachment(file: File | undefined) {
    if (!activeConversationID || !file) return;
    try {
      const form = new FormData();
      form.set("file", file);
      const response = await api<LegacyResponse<ConversationMessage>>(`/message/conversations/${activeConversationID}/messages/upload/`, { method: "POST", body: form });
      if (response.code !== 0 || !response.data) throw new Error("发送附件失败");
      setConversationMessages((current) => upsert(current, response.data!, (item) => item.id));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "发送附件失败"); }
  }

  const renderConversationMessage = (item: ConversationMessage) => <p key={item.id}><strong>{item.sender?.name || item.sender?.username || "系统"}</strong> {item.message_type === "file" || item.message_type === "image" ? <a href={item.metadata?.file_url || "#"} download>{item.metadata?.file_name || item.content}</a> : item.content}<small>{formatDate(item.created_at || "")}</small></p>;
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
	<section className="data-frame"><div className="resource-heading"><h2>沟通会话</h2></div><div className="tool-row"><label className="status-select"><span className="sr-only">会话类型</span><select aria-label="会话类型" value={conversationType} onChange={(event) => setConversationType(event.target.value as "direct" | "group")}><option value="direct">单聊</option><option value="group">群聊</option></select></label>{conversationType === "group" ? <input aria-label="群聊名称" value={conversationName} onChange={(event) => setConversationName(event.target.value)} placeholder="群聊名称" /> : null}<input aria-label="会话成员 ID" value={memberIDs} onChange={(event) => setMemberIDs(event.target.value)} placeholder="成员 ID，以逗号分隔" /><button type="button" className="secondary-command" onClick={() => void createConversation()}>创建会话</button></div><div className="detail-editor"><div>{conversations.length ? conversations.map((item) => <button type="button" key={item.id} className="secondary-command" onClick={() => setActiveConversationID(item.id)}>{item.name || (item.conversation_type === "direct" ? "单聊" : "未命名群聊")}{item.unread_count ? ` (${item.unread_count})` : ""}</button>) : <span className="empty-state">暂无沟通会话</span>}</div>{activeConversationID ? <div><div className="resource-heading"><h3>{conversations.find((item) => item.id === activeConversationID)?.name || "会话消息"}</h3></div><div className="message-thread">{conversationMessages.length ? conversationMessages.map(renderConversationMessage) : <p className="empty-state">暂无会话消息</p>}</div><div className="tool-row"><input aria-label="会话消息" value={conversationContent} onChange={(event) => setConversationContent(event.target.value)} placeholder="输入消息" /><label className="secondary-command">附件<input aria-label="发送会话附件" type="file" className="sr-only" onChange={(event) => void uploadConversationAttachment(event.target.files?.[0])} /></label><button type="button" className="primary-command" onClick={() => void sendConversationMessage()}>发送会话消息</button></div></div> : null}</div></section>
  </div>;
}

function formatDate(value: string) { return value ? value.replace("T", " ").slice(0, 16) : "-"; }
function upsert<T>(items: T[], value: T, key: (item: T) => number) { const index = items.findIndex((item) => key(item) === key(value)); return index < 0 ? [...items, value] : items.map((item, itemIndex) => itemIndex === index ? value : item); }
