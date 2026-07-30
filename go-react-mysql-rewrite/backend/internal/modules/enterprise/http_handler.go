package enterprise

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
	h.handle(mux, "GET /enterprise/enterprise_list/", "enterprise.view_enterprise", h.list)
	h.handle(mux, "GET /enterprise/enterprise_add/{id}/", "enterprise.view_enterprise", h.detail)
	h.handle(mux, "POST /enterprise/enterprise_add/", "enterprise.add_enterprise", h.create)
	h.handle(mux, "POST /enterprise/enterprise_add/{id}/", "enterprise.change_enterprise", h.update)
}

func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	mux.Handle(pattern, wrapped)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "企业数据加载失败", "data": []Enterprise{}})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "", "count": len(items), "data": items})
}

func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	id, ok := enterpriseID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "企业不存在", "data": nil})
		return
	}
	item, err := h.store.Get(r.Context(), id)
	if err != nil {
		message := "企业数据加载失败"
		if errors.Is(err, ErrNotFound) {
			message = "企业不存在"
		}
		writeJSON(w, map[string]any{"code": 1, "msg": message, "data": nil})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "", "data": item})
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	input, message := parseEnterprise(r)
	if message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if _, err := h.store.Create(r.Context(), input); err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "保存成功"})
}

func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, ok := enterpriseID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "企业不存在"})
		return
	}
	input, message := parseEnterprise(r)
	if message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if err := h.store.Update(r.Context(), id, input); err != nil {
		if errors.Is(err, ErrNotFound) {
			writeJSON(w, map[string]any{"code": 1, "msg": "企业不存在"})
			return
		}
		writeJSON(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "保存成功"})
}

func parseEnterprise(r *http.Request) (EnterpriseInput, string) {
	status := 1
	if value := r.FormValue("status"); value != "" {
		parsed, err := strconv.Atoi(value)
		if err != nil || (parsed != 0 && parsed != 1) {
			return EnterpriseInput{}, "状态参数错误"
		}
		status = parsed
	}
	input := EnterpriseInput{Title: strings.TrimSpace(r.FormValue("title")), City: strings.TrimSpace(r.FormValue("city")), Bank: strings.TrimSpace(r.FormValue("bank")), BankNumber: strings.TrimSpace(r.FormValue("bank_sn")), TaxNumber: strings.TrimSpace(r.FormValue("tax_num")), Phone: strings.TrimSpace(r.FormValue("phone")), Address: strings.TrimSpace(r.FormValue("address")), Remark: strings.TrimSpace(r.FormValue("remark")), Status: status}
	if input.Title == "" {
		return EnterpriseInput{}, "企业名称不能为空"
	}
	return input, ""
}

func enterpriseID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}

func writeJSON(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
