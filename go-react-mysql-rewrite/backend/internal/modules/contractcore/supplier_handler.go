package contractcore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(m *http.ServeMux) {
	h.registerBasicData(m)
	m.HandleFunc("GET /contract/supplier/datalist/", h.list)
	m.HandleFunc("POST /contract/supplier/add/", h.save)
	m.HandleFunc("POST /contract/supplier/edit/{id}/", h.save)
	m.HandleFunc("POST /contract/supplier/delete/{id}/", h.delete)
	if h.contracts != nil {
		h.registerContracts(m)
	}
	if h.purchases != nil {
		h.registerPurchases(m)
	}
	if h.lifecycle != nil {
		h.registerLifecycle(m)
		h.registerApprovalActions(m)
	}
	if h.details != nil && h.reviews != nil {
		h.registerAIReview(m)
	}
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	x, n, e := h.store.List(r.Context(), strings.TrimSpace(r.URL.Query().Get("search")))
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "获取失败", "data": []Supplier{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": n, "data": x})
}
func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	v, msg := input(r)
	if msg != "" {
		out(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	id := r.PathValue("id")
	if id == "" {
		x, e := h.store.Create(r.Context(), v)
		if e != nil {
			out(w, map[string]any{"code": 1, "msg": "保存失败"})
			return
		}
		out(w, map[string]any{"code": 0, "msg": "保存成功", "data": map[string]int64{"id": x.ID}})
		return
	}
	n, e := strconv.ParseInt(id, 10, 64)
	if e != nil || h.store.Update(r.Context(), n, v) != nil {
		out(w, map[string]any{"code": 1, "msg": "供应商不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "保存成功"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	n, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if e != nil || h.store.Delete(r.Context(), n) != nil {
		out(w, map[string]any{"code": 1, "msg": "供应商不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func input(r *http.Request) (Input, string) {
	v := Input{Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), ContactPerson: strings.TrimSpace(r.FormValue("contact_person")), ContactPhone: strings.TrimSpace(r.FormValue("contact_phone")), ContactEmail: strings.TrimSpace(r.FormValue("contact_email")), Address: strings.TrimSpace(r.FormValue("address")), TaxNumber: strings.TrimSpace(r.FormValue("tax_number")), BankAccount: strings.TrimSpace(r.FormValue("bank_account")), BankName: strings.TrimSpace(r.FormValue("bank_name")), CreditLevel: strings.TrimSpace(r.FormValue("credit_level")), BusinessScope: strings.TrimSpace(r.FormValue("business_scope")), Active: r.FormValue("is_active") != "false"}
	if v.Name == "" || v.Code == "" || v.ContactPerson == "" || v.ContactPhone == "" {
		return Input{}, "请填写供应商必填信息"
	}
	return v, ""
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
