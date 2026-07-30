package productioncompletion

import (
	"context"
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
	m.HandleFunc("GET /production/api/completion-red-flush/", h.listRedFlush)
	m.HandleFunc("POST /production/api/completion-red-flush/", h.createRedFlush)
	m.HandleFunc("POST /production/api/completion-red-flush/{id}/approve/", h.approveRedFlush)
	m.HandleFunc("POST /production/api/completion-red-flush/{id}/execute/", h.executeRedFlush)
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
func (h Handler) listRedFlush(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListRedFlush(r.Context())
	if e != nil {
		out(w, 1, "获取完工红冲失败", []RedFlush{})
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) createRedFlush(w http.ResponseWriter, r *http.Request) {
	var v RedFlushInput
	if json.NewDecoder(r.Body).Decode(&v) != nil || v.CompletionReportID < 1 || v.RedFlushQuantity <= 0 || !date(v.RedFlushDate) || strings.TrimSpace(v.RedFlushReason) == "" {
		out(w, 1, "完工红冲参数错误", nil)
		return
	}
	v.RedFlushReason = strings.TrimSpace(v.RedFlushReason)
	id, e := h.store.CreateRedFlush(r.Context(), v)
	if e != nil {
		out(w, 1, "创建完工红冲失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) approveRedFlush(w http.ResponseWriter, r *http.Request) {
	h.redFlushTransition(w, r, h.store.ApproveRedFlush, "审核")
}
func (h Handler) executeRedFlush(w http.ResponseWriter, r *http.Request) {
	h.redFlushTransition(w, r, h.store.ExecuteRedFlush, "执行")
}
func (h Handler) redFlushTransition(w http.ResponseWriter, r *http.Request, action func(context.Context, int64) error, label string) {
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if e != nil || id < 1 || action(r.Context(), id) != nil {
		out(w, 1, label+"完工红冲失败", nil)
		return
	}
	out(w, 0, label+"成功", nil)
}
func date(v string) bool { _, e := time.Parse("2006-01-02", v); return e == nil }
func out(w http.ResponseWriter, c int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
