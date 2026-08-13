package financecore

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /finance/expense/datalist/", h.list)
	m.HandleFunc("POST /finance/expense/add/", h.save)
	m.HandleFunc("POST /finance/expense/edit/{id}/", h.save)
	m.HandleFunc("POST /finance/expense/del/", h.del)
	m.HandleFunc("POST /finance/expense/del/{id}/", h.del)
	m.HandleFunc("POST /finance/expense/submit/", h.submit)
	m.HandleFunc("POST /finance/expense/approve/", h.approve)
	m.HandleFunc("POST /finance/expense/batch-approve/", h.batchApprove)
	m.HandleFunc("GET /finance/reimbursement/datalist/", h.list)
	m.HandleFunc("POST /finance/reimbursement/add/", h.save)
	m.HandleFunc("POST /finance/reimbursement/edit/{id}/", h.save)
	m.HandleFunc("POST /finance/reimbursement/del/", h.del)
	m.HandleFunc("POST /finance/reimbursement/submit/", h.submit)
	m.HandleFunc("POST /finance/reimbursement/approve/", h.approve)
	m.HandleFunc("POST /finance/reimbursement/batch/", h.batchApprove)
	m.HandleFunc("POST /finance/reimbursement/batch-approve/", h.batchApprove)
	if h.documents != nil {
		h.registerDocuments(m)
	}
	if h.bank != nil || h.statisticsStore != nil {
		h.registerBank(m)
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

func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	var payload struct {
		ExpenseID int64 `json:"expense_id"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		out(w, map[string]any{"code": 1, "msg": "无效的JSON数据"})
		return
	}
	if payload.ExpenseID < 1 {
		out(w, map[string]any{"code": 1, "msg": "缺少报销ID"})
		return
	}
	if h.approvals == nil {
		out(w, map[string]any{"code": 1, "msg": "报销审批服务未配置"})
		return
	}
	approvalID, err := h.approvals.SubmitExpenseApproval(r.Context(), userID, payload.ExpenseID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": expenseApprovalMessage(err, "提交失败")})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "提交成功", "approval_id": approvalID})
}

func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	var payload struct {
		ExpenseID int64  `json:"expense_id"`
		Action    string `json:"action"`
		Notes     string `json:"notes"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		out(w, map[string]any{"code": 1, "msg": "无效的JSON数据"})
		return
	}
	if payload.ExpenseID < 1 || strings.TrimSpace(payload.Action) == "" {
		out(w, map[string]any{"code": 1, "msg": "参数不完整"})
		return
	}
	action := "reject"
	if strings.EqualFold(strings.TrimSpace(payload.Action), "approved") {
		action = "approve"
	}
	if err := h.processExpenseApproval(r, userID, payload.ExpenseID, action, payload.Notes); err != nil {
		out(w, map[string]any{"code": 1, "msg": expenseApprovalMessage(err, "审批失败")})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "审批操作成功"})
}

func (h Handler) batchApprove(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	var payload struct {
		ExpenseIDs []int64 `json:"expense_ids"`
		IDs        []int64 `json:"ids"`
		Action     string  `json:"action"`
		Comment    string  `json:"comment"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		out(w, map[string]any{"code": 1, "msg": "无效的JSON数据"})
		return
	}
	if len(payload.ExpenseIDs) == 0 {
		payload.ExpenseIDs = payload.IDs
	}
	if len(payload.ExpenseIDs) == 0 || strings.TrimSpace(payload.Action) == "" {
		out(w, map[string]any{"code": 1, "msg": "参数不完整"})
		return
	}
	action := "reject"
	if strings.EqualFold(strings.TrimSpace(payload.Action), "approve") {
		action = "approve"
	}
	results := make([]map[string]any, 0, len(payload.ExpenseIDs))
	succeeded := 0
	for _, expenseID := range payload.ExpenseIDs {
		if expenseID < 1 {
			results = append(results, map[string]any{"id": expenseID, "success": false, "error": "该报销尚未提交审批"})
			continue
		}
		if err := h.processExpenseApproval(r, userID, expenseID, action, payload.Comment); err != nil {
			results = append(results, map[string]any{"id": expenseID, "success": false, "error": expenseApprovalErrorText(err)})
			continue
		}
		succeeded++
		results = append(results, map[string]any{"id": expenseID, "success": true})
	}
	code := 0
	if succeeded != len(results) {
		code = 1
	}
	out(w, map[string]any{"code": code, "msg": "成功审批 " + strconv.Itoa(succeeded) + " 条记录", "data": results})
}

func (h Handler) processExpenseApproval(r *http.Request, userID, expenseID int64, action, notes string) error {
	if h.approvals == nil {
		return errors.New("expense approval service unavailable")
	}
	return h.approvals.ProcessExpenseApproval(r.Context(), userID, expenseID, action, strings.TrimSpace(notes))
}

func expenseApprovalMessage(err error, fallback string) string {
	switch {
	case errors.Is(err, ErrExpenseNotFound):
		return "报销记录不存在"
	case errors.Is(err, ErrExpenseInvalidStatus):
		return "当前状态不允许提交"
	case errors.Is(err, ErrExpenseApprovalNotFound):
		return "该报销尚未提交审批"
	case errors.Is(err, ErrExpenseApprovalForbidden):
		return "当前用户没有待处理审批任务"
	case errors.Is(err, ErrExpenseApprovalFlowNotFound):
		return "未配置有效的报销审批流程"
	default:
		return fallback
	}
}

func expenseApprovalErrorText(err error) string {
	message := expenseApprovalMessage(err, "")
	if message != "" {
		return message
	}
	return err.Error()
}
