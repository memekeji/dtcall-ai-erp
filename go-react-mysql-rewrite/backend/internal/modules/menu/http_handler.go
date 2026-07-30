package menu

import (
	"context"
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
	actor      func(context.Context) (int64, bool)
}
type Option func(*Handler)

func WithAuthorizer(authorizer Authorizer) Option {
	return func(h *Handler) { h.authorizer = authorizer }
}
func WithActor(actor func(context.Context) (int64, bool)) Option {
	return func(h *Handler) { h.actor = actor }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /user/menu/", "", h.get)
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.authorizer != nil && permission != "" {
		handler = h.authorizer.Require(permission, next)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	if strings.HasSuffix(r.URL.Path, "/permissions/") {
		next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { h.permissions(w, r, pathID(r.URL.Path)) })
		if h.authorizer != nil {
			h.authorizer.Require("user.config_role_permission", next).ServeHTTP(w, r)
		} else {
			next.ServeHTTP(w, r)
		}
		return
	}
	next := http.HandlerFunc(h.getMenu)
	if h.authorizer != nil {
		h.authorizer.Require("user.view_menu", next).ServeHTTP(w, r)
	} else {
		next.ServeHTTP(w, r)
	}
}
func (h Handler) getMenu(w http.ResponseWriter, r *http.Request) {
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
func (h Handler) permissions(w http.ResponseWriter, r *http.Request, id int64) {
	menu, err := h.store.Get(r.Context(), id)
	if errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 404, "msg": "菜单不存在"})
		return
	}
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取菜单权限失败"})
		return
	}
	store, ok := h.store.(PermissionStore)
	if !ok {
		out(w, map[string]any{"code": 500, "msg": "获取菜单权限失败"})
		return
	}
	groupID, _ := strconv.ParseInt(r.URL.Query().Get("group_id"), 10, 64)
	userID := int64(0)
	if groupID <= 0 && h.actor != nil {
		userID, _ = h.actor(r.Context())
	}
	if groupID <= 0 && userID <= 0 {
		out(w, map[string]any{"code": 401, "msg": "登录已过期，请重新登录"})
		return
	}
	resource := menuResource(menu)
	if resource == "" {
		out(w, map[string]any{"code": 200, "msg": "success", "data": map[string]any{"menu_id": menu.ID, "menu_title": menu.Title, "menu_code": "", "view_permission": nil, "permissions": map[string]any{}}})
		return
	}
	permissions, err := store.Permissions(r.Context(), resource, groupID, userID)
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取菜单权限失败"})
		return
	}
	var view any
	related := []map[string]any{}
	for _, permission := range permissions {
		item := map[string]any{"id": permission.ID, "name": permission.Name, "codename": permission.Codename, "full_codename": permission.FullCodename, "checked": permission.Checked, "category": map[bool]string{true: "页面权限", false: "操作权限"}[strings.HasPrefix(permission.Codename, "view_")]}
		if permission.Codename == "view_"+resource {
			view = item
			continue
		}
		related = append(related, item)
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": map[string]any{"menu_id": menu.ID, "menu_title": menu.Title, "menu_code": resource, "view_permission": view, "permissions": map[string]any{menu.Title: related}}})
}
func menuResource(menu Menu) string {
	if strings.Contains(menu.Src, "/employee") || menu.Title == "员工管理" {
		return "employee"
	}
	if strings.Contains(menu.Src, "/group") || menu.Title == "角色管理" {
		return "role"
	}
	if strings.Contains(menu.Src, "/department") || menu.Title == "部门管理" {
		return "department"
	}
	if strings.Contains(menu.Src, "/position") || menu.Title == "岗位职称" {
		return "position"
	}
	if strings.Contains(menu.Src, "/menu") || menu.Title == "菜单管理" {
		return "menu"
	}
	return ""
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
