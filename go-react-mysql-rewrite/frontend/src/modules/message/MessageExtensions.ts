import { api } from "../../shared/api/client";

export type MessageCategory = { id: number; name: string; code: string; type: string; icon: string; description?: string; sort_order?: number; is_active?: boolean; created_at?: string };
export type NotificationPreference = { id: number; enable_email: boolean; enable_browser: boolean; quiet_hours_start: string; quiet_hours_end: string; notify_announcement: boolean; notify_approval: boolean; notify_task: boolean; notify_comment: boolean; notify_system: boolean; created_at?: string; updated_at?: string };
export type MessageStats = { total_count: number; unread_count: number; starred_count: number; category_stats: Record<string, { name: string; total: number; unread: number }> };
export type ShareContent = { results: Array<Record<string, unknown>>; count: number; type_filters: Array<{ id: string; label: string; count: number }> };

export function loadMessageCategories(search = "") {
  const query = search ? `?search=${encodeURIComponent(search)}` : "";
  return api<{ code: number; count: number; results: MessageCategory[] }>(`/message/categories/${query}`);
}

export function loadAllMessageCategories() {
  return api<{ code: number; results: MessageCategory[] }>("/message/categories/all/");
}

export function loadNotificationPreference() {
  return api<{ code: number; data: NotificationPreference }>("/message/preferences/");
}

export function updateNotificationPreference(values: Partial<NotificationPreference>) {
  return api<{ code: number; data: NotificationPreference }>("/message/preferences/update_settings/", { method: "POST", body: JSON.stringify(values), headers: { "Content-Type": "application/json" } });
}

export function loadMessageStats() {
  return api<MessageStats>("/message/stats/");
}

export function recallConversationMessage(conversationID: number, messageID: number) {
  return api<{ code: number; data: { message_id: number; conversation_message: unknown } }>(`/message/conversations/${conversationID}/messages/${messageID}/recall/`, { method: "POST" });
}

export function loadCollaboration(targetUserID: number) {
  return api<{ target_user: Record<string, unknown>; modules: unknown[] }>(`/message/collaboration/?target_user_id=${targetUserID}`);
}

export function loadShareContent(module: string, search = "", pageSize = 50) {
  const params = new URLSearchParams({ module });
  if (search) params.set("search", search);
  if (pageSize !== 50) params.set("page_size", String(pageSize));
  return api<ShareContent>(`/message/share/content/?${params}`);
}

export function executeCardAction(input: { action: string; module: string; item_id: number; message_id?: number; conversation_id?: number; comment?: string; decision?: string; [key: string]: unknown }) {
  return api<Record<string, unknown>>("/message/card/action/", { method: "POST", body: JSON.stringify(input), headers: { "Content-Type": "application/json" } });
}
