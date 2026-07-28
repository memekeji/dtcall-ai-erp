package role

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct {
	store      Store
	authorizer Authorizer
}
type Option func(*Handler)

func WithAuthorizer(a Authorizer) Option { return func(h *Handler) { h.authorizer = a } }
func NewHandler(s Store, opts ...Option) Handler {
	h := Handler{store: s}
	for _, o := range opts {
		o(&h)
	}
	return h
}
func (h Handler) Register(m *http.ServeMux) {
	h.handle(m, "GET /user/group/api/", "user.view_role", h.list)
	h.handle(m, "GET /user/group/all/", "user.view_role", h.all)
	h.handle(m, "GET /user/group/{id}/", "user.view_role", h.detail)
	h.handle(m, "POST /user/group/", "user.view_role", h.mutate)
	h.handle(m, "DELETE /user/group/", "user.delete_role", h.delete)
}

func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	switch {
	case r.URL.Path == "/user/group/create/":
		if h.authorizer != nil {
			h.authorizer.Require("user.add_role", http.HandlerFunc(h.create)).ServeHTTP(w, r)
			return
		}
		h.create(w, r)
	case strings.HasSuffix(r.URL.Path, "/update/"):
		if h.authorizer != nil {
			h.authorizer.Require("user.change_role", http.HandlerFunc(h.update)).ServeHTTP(w, r)
			return
		}
		h.update(w, r)
	case strings.HasSuffix(r.URL.Path, "/toggle-status/"):
		if h.authorizer != nil {
			h.authorizer.Require("user.toggle_role_status", http.HandlerFunc(h.toggle)).ServeHTTP(w, r)
			return
		}
		h.toggle(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) handle(m *http.ServeMux, p, perm string, fn http.HandlerFunc) {
	var x http.Handler = fn
	if h.authorizer != nil {
		x = h.authorizer.Require(perm, x)
	}
	m.Handle(p, x)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, total, err := h.store.List(r.Context(), ListFilter{Page: num(r.URL.Query().Get("page"), 1), Limit: num(r.URL.Query().Get("limit"), 20), Keyword: strings.TrimSpace(r.URL.Query().Get("keyword"))})
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取失败"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": map[string]any{"total": total, "items": roles(items)}})
}
func (h Handler) all(w http.ResponseWriter, r *http.Request) {
	items, _, err := h.store.List(r.Context(), ListFilter{Page: 1, Limit: 1000})
	if err != nil {
		out(w, map[string]any{"code": 500, "msg": "获取失败"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": roles(items)})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	v, e := h.get(r)
	if e != nil {
		out(w, map[string]any{"code": 404, "msg": "Group not found"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "success", "data": legacy(v)})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	v, ok := input(r)
	if !ok {
		out(w, map[string]any{"code": 400, "msg": "角色名称不能为空"})
		return
	}
	created, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, map[string]any{"code": 500, "msg": "创建失败"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "创建成功", "data": map[string]any{"id": created.ID, "name": created.Name}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	v, ok := input(r)
	id := id(r)
	if !ok {
		out(w, map[string]any{"code": 400, "msg": "角色名称不能为空"})
		return
	}
	if e := h.store.Update(r.Context(), id, v); e != nil {
		out(w, map[string]any{"code": 404, "msg": "角色不存在"})
		return
	}
	out(w, map[string]any{"code": 200, "msg": "更新成功"})
}
func (h Handler) toggle(w http.ResponseWriter, r *http.Request) {
	v, e := h.get(r)
	if e != nil {
		out(w, map[string]any{"code": 404, "msg": "角色不存在"})
		return
	}
	_ = h.store.SetStatus(r.Context(), v.ID, !v.Active)
	out(w, map[string]any{"code": 200, "msg": "状态更新成功", "data": map[string]any{"status": !v.Active}})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	_, e := h.get(r)
	if e != nil {
		out(w, map[string]any{"code": 404, "msg": "Group not found"})
		return
	}
	_ = h.store.Delete(r.Context(), id(r))
	out(w, map[string]any{"code": 200, "msg": "success"})
}
func (h Handler) get(r *http.Request) (Role, error) { return h.store.Get(r.Context(), id(r)) }
func input(r *http.Request) (RoleInput, bool) {
	n := strings.TrimSpace(r.FormValue("name"))
	return RoleInput{Name: n, Description: r.FormValue("description"), Active: r.FormValue("status") != "false"}, n != ""
}
func id(r *http.Request) int64 {
	value := r.PathValue("id")
	if value == "" {
		parts := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
		if len(parts) >= 3 {
			value = parts[2]
		}
	}
	v, _ := strconv.ParseInt(value, 10, 64)
	return v
}
func num(s string, d int) int {
	v, e := strconv.Atoi(s)
	if e != nil || v < 1 {
		return d
	}
	return v
}
func roles(v []Role) []map[string]any {
	x := make([]map[string]any, 0, len(v))
	for _, r := range v {
		x = append(x, legacy(r))
	}
	return x
}
func legacy(r Role) map[string]any {
	return map[string]any{"id": r.ID, "title": r.Name, "name": r.Name, "description": r.Description, "status": map[bool]int{true: 1, false: 0}[r.Active], "sort": 0, "departments": r.Departments}
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}

var _ = errors.Is
