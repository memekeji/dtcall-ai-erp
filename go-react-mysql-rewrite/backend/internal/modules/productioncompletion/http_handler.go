package productioncompletion

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct{ store Store }

func NewHandler(s Store) Handler { return Handler{s} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /production/api/completion/", h.list)
	m.HandleFunc("POST /production/api/completion/", h.create)
	m.HandleFunc("POST /production/api/completion/{id}/approve/", h.approve)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.List(r.Context())
	if e != nil {
		out(w, 1, "获取完工申报失败", []Report{})
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil || v.ProductionTaskID < 1 || v.ReportedQuantity <= 0 || v.QualifiedQuantity < 0 || v.DefectiveQuantity < 0 || v.QualifiedQuantity+v.DefectiveQuantity > v.ReportedQuantity || !date(v.ReportDate) {
		out(w, 1, "完工申报参数错误", nil)
		return
	}
	v.Remarks = strings.TrimSpace(v.Remarks)
	id, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, 1, "创建完工申报失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if e != nil || id < 1 || h.store.Approve(r.Context(), id) != nil {
		out(w, 1, "审核完工申报失败", nil)
		return
	}
	out(w, 0, "审核成功", nil)
}
func date(v string) bool { _, e := time.Parse("2006-01-02", v); return e == nil }
func out(w http.ResponseWriter, c int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
