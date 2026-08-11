package financecore

import (
	"context"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) registerDocuments(m *http.ServeMux) {
	m.HandleFunc("GET /finance/invoice/datalist/", h.invoiceList)
	m.HandleFunc("GET /finance/receiveinvoice/datalist/", h.invoiceList)
	m.HandleFunc("POST /finance/invoice/add/", h.invoiceSave)
	m.HandleFunc("POST /finance/invoice/edit/{id}/", h.invoiceSave)
	m.HandleFunc("POST /finance/invoice/del/{id}/", h.invoiceDelete)
	m.HandleFunc("POST /finance/invoice/del/", h.invoiceDelete)
	m.HandleFunc("GET /finance/income/datalist/", h.incomeList)
	m.HandleFunc("GET /finance/paymentreceive/datalist/", h.incomeList)
	m.HandleFunc("POST /finance/income/add/", h.incomeCreate)
	m.HandleFunc("POST /finance/income/del/{id}/", h.incomeDelete)
	m.HandleFunc("POST /finance/income/del/", h.incomeDelete)
	m.HandleFunc("GET /finance/payment/datalist/", h.paymentList)
	m.HandleFunc("POST /finance/payment/add/", h.paymentCreate)
	m.HandleFunc("POST /finance/payment/del/{id}/", h.paymentDelete)
	m.HandleFunc("POST /finance/payment/del/", h.paymentDelete)
}

func (h Handler) invoiceList(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	items, count, err := h.documents.ListInvoices(r.Context(), strings.TrimSpace(r.URL.Query().Get("keywords")))
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "发票加载失败", "data": []Invoice{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": count, "data": items})
}
func (h Handler) invoiceSave(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	input, message := invoiceInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if raw := r.PathValue("id"); raw != "" {
		id, err := strconv.ParseInt(raw, 10, 64)
		if err != nil || id < 1 || h.documents.UpdateInvoice(r.Context(), id, input) != nil {
			out(w, map[string]any{"code": 1, "msg": "发票不存在或无法更新"})
			return
		}
		out(w, map[string]any{"code": 0, "msg": "更新成功"})
		return
	}
	item, err := h.documents.CreateInvoice(r.Context(), input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "发票编号重复或保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "添加成功", "data": item})
}
func (h Handler) invoiceDelete(w http.ResponseWriter, r *http.Request) {
	h.documentDelete(w, r, h.documents.DeleteInvoice, "发票")
}

func (h Handler) incomeList(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	items, count, err := h.documents.ListIncomes(r.Context(), strings.TrimSpace(r.URL.Query().Get("keywords")))
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "回款加载失败", "data": []Income{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": count, "data": items})
}
func (h Handler) incomeCreate(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	input, message := incomeInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.documents.CreateIncome(r.Context(), input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "回款保存失败，请确认发票余额"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "添加成功", "data": item})
}
func (h Handler) incomeDelete(w http.ResponseWriter, r *http.Request) {
	h.documentDelete(w, r, h.documents.DeleteIncome, "回款")
}

func (h Handler) paymentList(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	items, count, err := h.documents.ListPayments(r.Context(), strings.TrimSpace(r.URL.Query().Get("keywords")))
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "付款加载失败", "data": []Payment{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": count, "data": items})
}
func (h Handler) paymentCreate(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	input, message := paymentInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.documents.CreatePayment(r.Context(), input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "付款保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "添加成功", "data": item})
}
func (h Handler) paymentDelete(w http.ResponseWriter, r *http.Request) {
	h.documentDelete(w, r, h.documents.DeletePayment, "付款")
}

func (h Handler) documentDelete(w http.ResponseWriter, r *http.Request, deleteFn func(context.Context, int64) error, noun string) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	rawID := r.PathValue("id")
	if rawID == "" {
		rawID = r.FormValue("id")
	}
	id, err := strconv.ParseInt(rawID, 10, 64)
	if err != nil || id < 1 || deleteFn(r.Context(), id) != nil {
		out(w, map[string]any{"code": 1, "msg": noun + "不存在或无法删除"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}

func (h Handler) documentLoggedIn(w http.ResponseWriter, r *http.Request) bool {
	if _, ok := h.uid(r); ok {
		return true
	}
	out(w, map[string]any{"code": 401, "msg": "登录已过期"})
	return false
}

func invoiceInput(r *http.Request) (InvoiceInput, string) {
	input := InvoiceInput{Code: strings.TrimSpace(r.FormValue("code")), Amount: strings.TrimSpace(r.FormValue("amount")), InvoiceTitle: strings.TrimSpace(r.FormValue("invoice_title")), InvoiceTax: strings.TrimSpace(r.FormValue("invoice_tax")), Remark: strings.TrimSpace(r.FormValue("remark")), CustomerID: documentID(r.FormValue("customer_id")), ContractID: documentID(r.FormValue("contract_id")), ProjectID: documentID(r.FormValue("project_id")), InvoiceType: documentID(r.FormValue("invoice_type"))}
	if input.Code == "" || input.InvoiceTitle == "" {
		return InvoiceInput{}, "请填写发票号码和开票抬头"
	}
	if message := documentAmount(input.Amount, "发票金额"); message != "" {
		return InvoiceInput{}, message
	}
	if input.InvoiceType < 1 || input.InvoiceType > 3 {
		return InvoiceInput{}, "请选择发票类型"
	}
	return input, ""
}

func incomeInput(r *http.Request) (IncomeInput, string) {
	input := IncomeInput{InvoiceID: documentID(r.FormValue("invoice_id")), Amount: strings.TrimSpace(r.FormValue("amount")), IncomeDate: documentDate(r.FormValue("income_date")), Remark: strings.TrimSpace(r.FormValue("remark"))}
	if input.InvoiceID < 1 {
		return IncomeInput{}, "请选择关联发票"
	}
	if message := documentAmount(input.Amount, "回款金额"); message != "" {
		return IncomeInput{}, message
	}
	if input.IncomeDate == "" {
		return IncomeInput{}, "请选择回款日期"
	}
	return input, ""
}

func paymentInput(r *http.Request) (PaymentInput, string) {
	input := PaymentInput{ExpenseID: documentID(r.FormValue("expense_id")), CustomerID: documentID(r.FormValue("customer_id")), OrderID: documentID(r.FormValue("order_id")), PurchaseOrderID: documentID(r.FormValue("purchase_order_id")), PurchaseContractID: documentID(r.FormValue("purchase_contract_id")), ProjectID: documentID(r.FormValue("project_id")), Amount: strings.TrimSpace(r.FormValue("amount")), PaymentDate: documentDate(r.FormValue("payment_date")), Remark: strings.TrimSpace(r.FormValue("remark"))}
	if message := documentAmount(input.Amount, "付款金额"); message != "" {
		return PaymentInput{}, message
	}
	if input.PaymentDate == "" {
		return PaymentInput{}, "请选择付款日期"
	}
	return input, ""
}

func documentID(raw string) int64 {
	value, _ := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	return value
}
func documentAmount(raw, label string) string {
	value, err := strconv.ParseFloat(raw, 64)
	if err != nil || value <= 0 {
		return label + "必须大于0"
	}
	return ""
}
func documentDate(raw string) string {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return ""
	}
	if unix, err := strconv.ParseInt(raw, 10, 64); err == nil && unix > 0 {
		return time.Unix(unix, 0).Format("2006-01-02 15:04:05")
	}
	for _, layout := range []string{"2006-01-02", "2006-01-02 15:04:05", time.RFC3339} {
		if parsed, err := time.ParseInLocation(layout, raw, time.Local); err == nil {
			return parsed.Format("2006-01-02 15:04:05")
		}
	}
	return ""
}
