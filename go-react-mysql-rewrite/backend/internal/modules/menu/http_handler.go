package menu

import (
	"encoding/json"
	"errors"
	"net/http"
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
	h.handle(mux, "GET /user/menu/", "user.view_menu", h.get)
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, next)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	if id := pathID(r.URL.Path); id > 0 {
		h.detail(w, r, id)
		return
	}
	f := Filter{Page: number(r.URL.Query().Get("page"), 1), Limit: number(r.URL.Query().Get("limit"), 20), Keyword: strings.TrimSpace(r.URL.Query().Get("keyword"))}
	if status, ok := statusFilter(r.URL.Query().Get("status")); ok {
		f.Status = &status
	}
	items, total, err := h.store.List(r.Context(), f)
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取菜单失败"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": map[string]any{"total": total, "items": legacyMenus(items)}})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request, id int64) {
	item, err := h.store.Get(r.Context(), id)
	if errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 404, "msg": "Menu not found"})
		return
	}
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取菜单失败"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": legacy(item)})
}
func legacyMenus(items []Menu) []map[string]any {
	data := make([]map[string]any, 0, len(items))
	for _, item := range items {
		data = append(data, legacy(item))
	}
	return data
}
func legacy(item Menu) map[string]any {
	return map[string]any{"id": item.ID, "pid": item.ParentID, "title": item.Title, "name": "", "src": item.Src, "module": item.ModuleID, "icon": item.Icon, "is_menu": true, "sort": item.Sort, "status": item.Status, "create_time": stamp(item.CreatedAt), "update_time": stamp(item.UpdatedAt)}
}
func number(value string, fallback int) int {
	parsed, err := strconv.Atoi(value)
	if err != nil || parsed < 1 {
		return fallback
	}
	return parsed
}
func statusFilter(value string) (int, bool) {
	switch value {
	case "enabled":
		return 1, true
	case "disabled":
		return 0, true
	default:
		return 0, false
	}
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
