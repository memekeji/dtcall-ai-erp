package productionplan

import (
	"encoding/json"
	"net/http"
	"strconv"
	"time"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /production/api/plan/", h.list)
	m.HandleFunc("POST /production/api/plan/", h.create)
	m.HandleFunc("POST /production/api/plan/{id}/review/", h.transition("review"))
	m.HandleFunc("POST /production/api/plan/{id}/start/", h.transition("start"))
	m.HandleFunc("POST /production/api/plan/{id}/complete/", h.transition("complete"))
	m.HandleFunc("POST /production/api/plan/{id}/cancel/", h.transition("cancel"))
	m.HandleFunc("POST /production/api/plan/{id}/suspend/", h.transition("suspend"))
	m.HandleFunc("POST /production/api/plan/{id}/resume/", h.transition("resume"))
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.List(r.Context(), Filter{})
	if e != nil {
		out(w, 1, "生产计划加载失败", []Plan{})
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil || v.Name == "" || v.Quantity <= 0 || v.Unit == "" || !date(v.PlanStartDate) || !date(v.PlanEndDate) || v.PlanEndDate < v.PlanStartDate {
		out(w, 1, "生产计划参数错误", nil)
		return
	}
	id, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, 1, "创建生产计划失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) transition(action string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
		if e != nil || h.store.Transition(r.Context(), id, action) != nil {
			out(w, 1, "生产计划状态不允许该操作", nil)
			return
		}
		out(w, 0, "操作成功", nil)
	}
}
func date(v string) bool { _, e := time.Parse("2006-01-02", v); return e == nil }
func out(w http.ResponseWriter, c int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
