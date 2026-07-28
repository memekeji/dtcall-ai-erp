package operationlog

import (
	"encoding/json"
	"errors"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type Handler struct {
	store      Store
	authorizer Authorizer
}
type Option func(*Handler)

func WithAuthorizer(authorizer Authorizer) Option {
	return func(h *Handler) { h.authorizer = authorizer }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
func (h Handler) Register(mux *http.ServeMux) {
	var handler http.Handler = http.HandlerFunc(h.get)
	if h.authorizer != nil {
		handler = h.authorizer.Require("user.view_systemoperationlog", handler)
	}
	mux.Handle("GET /user/log/", handler)
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	if id := pathID(r.URL.Path); id > 0 {
		h.detail(w, r, id)
		return
	}
	f := Filter{Page: number(r.URL.Query().Get("page"), 1), Limit: number(r.URL.Query().Get("limit"), 20), Keyword: strings.TrimSpace(r.URL.Query().Get("keyword")), Action: strings.TrimSpace(r.URL.Query().Get("action"))}
	items, total, err := h.store.List(r.Context(), f)
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取日志失败"})
		return
	}
	data := make([]map[string]any, 0, len(items))
	for _, item := range items {
		data = append(data, legacy(item))
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": map[string]any{"total": total, "items": data}})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request, id int64) {
	item, err := h.store.Get(r.Context(), id)
	if errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 404, "msg": "Log not found"})
		return
	}
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取日志失败"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": legacy(item)})
}
func legacy(item Log) map[string]any {
	return map[string]any{"id": item.ID, "user": item.Username, "action": item.Action, "ip_address": item.IP, "user_agent": "", "created_at": stamp(item.CreatedAt), "details": sanitize(item.Details)}
}

var sensitive = regexp.MustCompile(`(?i)(password|pwd|passwd|token|secret|api[_-]?key|authorization)[\s=:]+[^\s'",}]+|\d{11}(?:\d{4})?|\d{16,19}`)

func sanitize(value string) string {
	return sensitive.ReplaceAllStringFunc(value, func(match string) string {
		if len(match) <= 4 {
			return strings.Repeat("*", len(match))
		}
		return match[:2] + strings.Repeat("*", len(match)-4) + match[len(match)-2:]
	})
}
func number(value string, fallback int) int {
	parsed, err := strconv.Atoi(value)
	if err != nil || parsed < 1 {
		return fallback
	}
	return parsed
}
func pathID(path string) int64 {
	for _, part := range strings.Split(strings.Trim(path, "/"), "/") {
		if id, err := strconv.ParseInt(part, 10, 64); err == nil {
			return id
		}
	}
	return 0
}
func stamp(value time.Time) string {
	if value.IsZero() {
		return ""
	}
	return value.Format("2006-01-02 15:04:05")
}
func out(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
