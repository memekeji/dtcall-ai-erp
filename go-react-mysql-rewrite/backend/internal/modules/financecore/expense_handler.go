package financecore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /finance/expense/datalist/", h.list)
	m.HandleFunc("POST /finance/expense/add/", h.save)
	m.HandleFunc("POST /finance/expense/edit/{id}/", h.save)
	m.HandleFunc("POST /finance/expense/del/{id}/", h.del)
	m.HandleFunc("GET /finance/reimbursement/datalist/", h.list)
	m.HandleFunc("POST /finance/reimbursement/add/", h.save)
	m.HandleFunc("POST /finance/reimbursement/edit/{id}/", h.save)
	m.HandleFunc("POST /finance/reimbursement/del/", h.del)
	if h.documents != nil {
		h.registerDocuments(m)
	}
}
func (h Handler) uid(r *http.Request) (int64, bool) {
	if h.u == nil {
		return 0, false
	}
	return h.u(r)
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(v)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	u, ok := h.uid(r)
	if !ok {
		out(w, map[string]any{"code": 401})
		return
	}
	x, n, e := h.s.List(r.Context(), u, r.URL.Query().Get("code"))
	if e != nil {
		out(w, map[string]any{"code": 1, "data": []Expense{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": n, "data": x})
}
func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r)
	v, e := input(r)
	if !ok || e != "" {
		out(w, map[string]any{"code": 1, "msg": e})
		return
	}
	id := r.PathValue("id")
	if id == "" {
		x, e := h.s.Create(r.Context(), userID, v)
		if e != nil {
			out(w, map[string]any{"code": 1})
			return
		}
		out(w, map[string]any{"code": 0, "data": x})
		return
	}
	n, _ := strconv.ParseInt(id, 10, 64)
	if h.s.Update(r.Context(), n, v) != nil {
		out(w, map[string]any{"code": 1})
		return
	}
	out(w, map[string]any{"code": 0})
}
func (h Handler) del(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.uid(r); !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	id := r.PathValue("id")
	if id == "" {
		id = r.FormValue("id")
	}
	n, _ := strconv.ParseInt(id, 10, 64)
	if h.s.Delete(r.Context(), n) != nil {
		out(w, map[string]any{"code": 1})
		return
	}
	out(w, map[string]any{"code": 0})
}
func input(r *http.Request) (Input, string) {
	c := strings.TrimSpace(r.FormValue("cost"))
	if c == "" {
		return Input{}, "请填写报销金额"
	}
	m, _ := strconv.ParseInt(r.FormValue("income_month"), 10, 64)
	t, _ := strconv.ParseInt(r.FormValue("expense_time"), 10, 64)
	return Input{Cost: c, IncomeMonth: m, ExpenseTime: t, Remark: r.FormValue("remark")}, ""
}
