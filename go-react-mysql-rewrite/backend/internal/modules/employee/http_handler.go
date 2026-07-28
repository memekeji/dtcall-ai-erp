package employee

import (
	"encoding/json"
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

func WithAuthorizer(a Authorizer) Option { return func(h *Handler) { h.authorizer = a } }
func NewHandler(s Store, o ...Option) Handler {
	h := Handler{store: s}
	for _, v := range o {
		v(&h)
	}
	return h
}
func (h Handler) Register(m *http.ServeMux) {
	var x http.Handler = http.HandlerFunc(h.list)
	if h.authorizer != nil {
		x = h.authorizer.Require("user.view_employee", x)
	}
	m.Handle("GET /user/admin/list/", x)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	f := Filter{Page: num(r.URL.Query().Get("page"), 1), Limit: num(r.URL.Query().Get("limit"), 20), Keyword: strings.TrimSpace(r.URL.Query().Get("keyword"))}
	f.DepartmentID, _ = strconv.ParseInt(first(r.URL.Query().Get("department_id"), r.URL.Query().Get("dept_id")), 10, 64)
	if s := r.URL.Query().Get("status"); s != "" {
		v, e := strconv.Atoi(s)
		if e == nil {
			f.Status = &v
		}
	}
	items, count, e := h.store.List(r.Context(), f)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "获取员工列表失败", "count": 0, "data": []any{}})
		return
	}
	data := []map[string]any{}
	for _, v := range items {
		data = append(data, map[string]any{"id": v.ID, "username": v.Username, "name": v.Name, "job_number": v.JobNumber, "mobile": v.Mobile, "email": v.Email, "thumb": first(v.Thumb, "/static/img/user-avatar.png"), "department_name": v.DepartmentName, "position_name": v.PositionName, "type": first(v.Type, "普通员工"), "status": v.Status, "entry_time": day(v.EntryAt), "create_time": stamp(v.CreatedAt), "last_login_time": stamp(v.LastLoginAt)})
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": data})
}
func num(s string, d int) int {
	v, e := strconv.Atoi(s)
	if e != nil || v < 1 {
		return d
	}
	return v
}
func first(a, b string) string {
	if a != "" {
		return a
	}
	return b
}
func day(t time.Time) string {
	if t.IsZero() {
		return ""
	}
	return t.Format("2006-01-02")
}
func stamp(t time.Time) string {
	if t.IsZero() {
		return ""
	}
	return t.Format("2006-01-02 15:04:05")
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
