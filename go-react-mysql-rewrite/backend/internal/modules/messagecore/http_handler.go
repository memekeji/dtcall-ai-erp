package messagecore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /message/messages/", h.list)
	h.handle(mux, "POST /message/messages/{id}/read/", h.markRead)
	h.handle(mux, "GET /message/unread-count/", h.unreadCount)
	h.handle(mux, "GET /message/conversations/", h.listConversations)
	h.handle(mux, "POST /message/conversations/", h.createConversation)
	h.handle(mux, "GET /message/conversations/{id}/messages/", h.listConversationMessages)
	h.handle(mux, "POST /message/conversations/{id}/messages/", h.sendConversationMessage)
	h.handle(mux, "POST /message/conversations/{id}/read/", h.markConversationRead)
}

func (h Handler) listConversations(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", []Conversation{})
		return
	}
	items, err := h.store.ListConversations(request.Context(), userID)
	if err != nil {
		conversationOut(writer, 1, "会话加载失败", []Conversation{})
		return
	}
	conversationOut(writer, 0, "success", items)
}

func (h Handler) createConversation(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	var input ConversationInput
	if json.NewDecoder(request.Body).Decode(&input) != nil {
		conversationOut(writer, 1, "会话参数错误", nil)
		return
	}
	input.ConversationType, input.Name = strings.TrimSpace(input.ConversationType), strings.TrimSpace(input.Name)
	if (input.ConversationType != "direct" && input.ConversationType != "group") || len(input.MemberIDs) == 0 || (input.ConversationType == "group" && input.Name == "") {
		conversationOut(writer, 1, "会话参数错误", nil)
		return
	}
	item, err := h.store.CreateConversation(request.Context(), userID, input)
	if err != nil {
		conversationOut(writer, 1, "创建会话失败", nil)
		return
	}
	conversationOut(writer, 0, "创建成功", item)
}

func (h Handler) listConversationMessages(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", []ConversationMessage{})
		return
	}
	if !valid {
		conversationOut(writer, 1, "会话不存在", []ConversationMessage{})
		return
	}
	items, err := h.store.ListConversationMessages(request.Context(), userID, conversationID)
	if err != nil {
		conversationOut(writer, 1, "会话消息加载失败", []ConversationMessage{})
		return
	}
	conversationOut(writer, 0, "success", items)
}

func (h Handler) sendConversationMessage(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	var input ConversationMessageInput
	if !valid || json.NewDecoder(request.Body).Decode(&input) != nil {
		conversationOut(writer, 1, "消息参数错误", nil)
		return
	}
	input.Content, input.MessageType = strings.TrimSpace(input.Content), strings.TrimSpace(input.MessageType)
	if input.Content == "" {
		conversationOut(writer, 1, "消息内容不能为空", nil)
		return
	}
	if input.MessageType == "" {
		input.MessageType = "text"
	}
	if input.MessageType != "text" && input.MessageType != "image" && input.MessageType != "file" && input.MessageType != "system" && input.MessageType != "task" {
		conversationOut(writer, 1, "消息类型错误", nil)
		return
	}
	item, err := h.store.SendConversationMessage(request.Context(), userID, conversationID, input)
	if err != nil {
		conversationOut(writer, 1, "发送消息失败", nil)
		return
	}
	conversationOut(writer, 0, "发送成功", item)
}

func (h Handler) markConversationRead(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	if !valid {
		conversationOut(writer, 1, "会话不存在", nil)
		return
	}
	count, err := h.store.MarkConversationRead(request.Context(), userID, conversationID)
	if err != nil {
		conversationOut(writer, 1, "会话已读标记失败", nil)
		return
	}
	conversationOut(writer, 0, "已读", map[string]int{"read_count": count})
}

func (h Handler) handle(mux *http.ServeMux, pattern string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require("message.view_message", wrapped)
	}
	mux.Handle(pattern, wrapped)
}

func (h Handler) userID(request *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(request)
}

func (h Handler) list(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期", "count": 0, "results": []Message{}})
		return
	}
	filter := Filter{
		Search:       strings.TrimSpace(request.URL.Query().Get("search")),
		CategoryType: strings.TrimSpace(request.URL.Query().Get("category_type")),
		IsRead:       boolQuery(request, "is_read"),
		IsStarred:    boolQuery(request, "is_starred"),
	}
	items, count, err := h.store.List(request.Context(), userID, filter)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息数据加载失败", "count": 0, "results": []Message{}})
		return
	}
	writeJSON(writer, map[string]any{"count": count, "results": items})
}

func (h Handler) markRead(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	messageID, err := strconv.ParseInt(request.PathValue("id"), 10, 64)
	if err != nil || messageID < 1 {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息不存在"})
		return
	}
	if err := h.store.MarkRead(request.Context(), userID, messageID); err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息标记失败"})
		return
	}
	writeJSON(writer, map[string]any{"status": "success"})
}

func (h Handler) unreadCount(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"unread_count": 0})
		return
	}
	count, err := h.store.UnreadCount(request.Context(), userID)
	if err != nil {
		writeJSON(writer, map[string]any{"unread_count": 0})
		return
	}
	writeJSON(writer, map[string]any{"unread_count": count})
}

func boolQuery(request *http.Request, name string) *bool {
	value := strings.TrimSpace(request.URL.Query().Get(name))
	if value == "" {
		return nil
	}
	parsed, err := strconv.ParseBool(value)
	if err != nil {
		return nil
	}
	return &parsed
}

func writeJSON(writer http.ResponseWriter, value any) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(writer).Encode(value)
}

func conversationID(request *http.Request) (int64, bool) {
	value, err := strconv.ParseInt(request.PathValue("id"), 10, 64)
	return value, err == nil && value > 0
}
func conversationOut(writer http.ResponseWriter, code int, message string, data any) {
	writeJSON(writer, map[string]any{"code": code, "msg": message, "data": data, "success": code == 0})
}
