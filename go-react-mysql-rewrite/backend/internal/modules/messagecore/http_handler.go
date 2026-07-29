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
