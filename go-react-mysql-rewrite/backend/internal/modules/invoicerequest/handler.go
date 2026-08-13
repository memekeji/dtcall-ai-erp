package invoicerequest

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /finance/invoice-request/", h.list)
	mux.HandleFunc("GET /finance/invoice-request/datalist/", h.list)
	mux.HandleFunc("POST /finance/invoice-request/add/", h.create)
	mux.HandleFunc("GET /finance/invoice-request/detail/{id}/", h.detail)
	mux.HandleFunc("POST /finance/invoice-request/approval/", h.approve)
}

func (h Handler) uid(r *http.Request) (int64, bool) {
	if h.user == nil { return 0, false }
	return h.user(r)
}
func reply(w http.ResponseWriter, payload any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(payload)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r); if !ok { reply(w, map[string]any{"code": 401, "msg": "登录已过期", "data": []Request{}}); return }
	items, count, err := h.store.List(r.Context(), userID, strings.TrimSpace(r.URL.Query().Get("tab")))
	if err != nil { reply(w, map[string]any{"code": 1, "msg": "获取数据失败", "data": []Request{}}); return }
	reply(w, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.uid(r); !ok { reply(w, map[string]any{"code": 401, "msg": "登录已过期"}); return }
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64); if err != nil || id < 1 { reply(w, map[string]any{"code": 1, "msg": "申请不存在"}); return }
	item, err := h.store.Get(r.Context(), id)
	if errors.Is(err, ErrNotFound) { reply(w, map[string]any{"code": 1, "msg": "申请不存在"}); return }
	if err != nil { reply(w, map[string]any{"code": 1, "msg": "获取详情失败"}); return }
	reply(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r); if !ok { reply(w, map[string]any{"code": 401, "msg": "登录已过期"}); return }
	input, message := requestInput(r)
	if message != "" { reply(w, map[string]any{"code": 1, "msg": message}); return }
	item, err := h.store.Create(r.Context(), userID, input)
	if err != nil { reply(w, map[string]any{"code": 1, "msg": "创建开票申请失败"}); return }
	reply(w, map[string]any{"code": 0, "msg": "申请成功", "data": item})
}
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r); if !ok { reply(w, map[string]any{"code": 401, "msg": "登录已过期"}); return }
	var payload struct { RequestID int64 `json:"request_id"`; Action string `json:"action"`; Comment string `json:"comment"` }
	if json.NewDecoder(r.Body).Decode(&payload) != nil { reply(w, map[string]any{"code": 1, "msg": "无效的JSON数据"}); return }
	action := strings.TrimSpace(payload.Action)
	if payload.RequestID < 1 || (action != "approved" && action != "rejected") { reply(w, map[string]any{"code": 1, "msg": "参数不完整"}); return }
	item, err := h.store.Approve(r.Context(), userID, payload.RequestID, action, strings.TrimSpace(payload.Comment))
	if errors.Is(err, ErrNotFound) { reply(w, map[string]any{"code": 1, "msg": "申请不存在"}); return }
	if errors.Is(err, ErrAlreadyHandled) { reply(w, map[string]any{"code": 1, "msg": "该申请已被处理"}); return }
	if err != nil { reply(w, map[string]any{"code": 1, "msg": "审批失败"}); return }
	reply(w, map[string]any{"code": 0, "msg": "审批成功", "data": item})
}
func requestInput(r *http.Request) (Input, string) {
	orderID, _ := strconv.ParseInt(strings.TrimSpace(r.FormValue("order_id")), 10, 64)
	if orderID < 1 { return Input{}, "请选择关联订单" }
	amount := strings.TrimSpace(r.FormValue("amount")); amountValue, err := strconv.ParseFloat(amount, 64)
	if err != nil || amountValue <= 0 { return Input{}, "开票金额必须大于0" }
	invoiceType, _ := strconv.ParseInt(strings.TrimSpace(r.FormValue("invoice_type")), 10, 64)
	if invoiceType < 1 || invoiceType > 3 { return Input{}, "请选择发票类型" }
	title, reason := strings.TrimSpace(r.FormValue("invoice_title")), strings.TrimSpace(r.FormValue("reason"))
	if title == "" || reason == "" { return Input{}, "请填写开票抬头和申请理由" }
	return Input{OrderID: orderID, Amount: amount, InvoiceType: invoiceType, InvoiceTitle: title, TaxNumber: strings.TrimSpace(r.FormValue("tax_number")), Reason: reason, Remark: strings.TrimSpace(r.FormValue("remark"))}, ""
}
