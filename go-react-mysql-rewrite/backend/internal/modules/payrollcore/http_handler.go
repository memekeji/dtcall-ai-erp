package payrollcore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	redirectPage := func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "/#payroll", http.StatusTemporaryRedirect)
	}
	mux.HandleFunc("GET /payroll/", redirectPage)
	mux.HandleFunc("GET /payroll/periods/", redirectPage)
	mux.HandleFunc("GET /payroll/payslips/", redirectPage)
	mux.HandleFunc("GET /payroll/periods/data/", h.periods)
	mux.HandleFunc("POST /payroll/periods/", h.periodRoutes)
	mux.HandleFunc("GET /payroll/payslips/data/", h.payslips)
	mux.HandleFunc("POST /payroll/payslips/", h.payslipRoutes)
}
func (h Handler) periodRoutes(w http.ResponseWriter, r *http.Request) {
	tail := strings.Trim(strings.TrimPrefix(r.URL.Path, "/payroll/periods/"), "/")
	if tail == "create" {
		h.createPeriod(w, r)
		return
	}
	parts := strings.Split(tail, "/")
	if len(parts) == 2 && parts[1] == "generate" {
		r.SetPathValue("id", parts[0])
		h.generate(w, r)
		return
	}
	http.NotFound(w, r)
}
func (h Handler) payslipRoutes(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/payroll/payslips/"), "/"), "/")
	if len(parts) == 2 && parts[1] == "paid" {
		r.SetPathValue("id", parts[0])
		h.markPaid(w, r)
		return
	}
	http.NotFound(w, r)
}
func (h Handler) periods(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListPeriods(r.Context())
	respond(w, items, err)
}
func (h Handler) createPeriod(w http.ResponseWriter, r *http.Request) {
	input := PeriodInput{Year: integer(r.FormValue("year")), Month: integer(r.FormValue("month")), Name: strings.TrimSpace(r.FormValue("name")), WorkDays: strings.TrimSpace(r.FormValue("work_days")), LeaveDeductionRate: strings.TrimSpace(r.FormValue("leave_deduction_rate")), OvertimeHourRate: strings.TrimSpace(r.FormValue("overtime_hour_rate"))}
	if input.Year < 2000 || input.Month < 1 || input.Month > 12 {
		fail(w, "请输入有效的工资年月")
		return
	}
	if input.Name == "" {
		input.Name = strconv.FormatInt(input.Year, 10) + "年" + strconv.FormatInt(input.Month, 10) + "月"
	}
	if input.WorkDays == "" {
		input.WorkDays = "22"
	}
	if input.LeaveDeductionRate == "" {
		input.LeaveDeductionRate = "1"
	}
	if input.OvertimeHourRate == "" {
		input.OvertimeHourRate = "1.5"
	}
	item, err := h.store.CreatePeriod(r.Context(), input)
	respond(w, item, err)
}
func (h Handler) generate(w http.ResponseWriter, r *http.Request) {
	count, err := h.store.GeneratePayslips(r.Context(), pathID(r))
	if err != nil {
		fail(w, "工资单生成失败")
		return
	}
	output(w, map[string]any{"code": 0, "msg": "工资单已生成", "count": count})
}
func (h Handler) payslips(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListPayslips(r.Context(), integer(r.URL.Query().Get("period")))
	respond(w, items, err)
}
func (h Handler) markPaid(w http.ResponseWriter, r *http.Request) {
	if err := h.store.MarkPaid(r.Context(), pathID(r)); err != nil {
		fail(w, "工资单不存在或已锁定")
		return
	}
	output(w, map[string]any{"code": 0, "msg": "工资单已标记为已发放"})
}
func integer(value string) int64 {
	value = strings.TrimSpace(value)
	n, _ := strconv.ParseInt(value, 10, 64)
	return n
}
func pathID(r *http.Request) int64 { return integer(r.PathValue("id")) }
func respond(w http.ResponseWriter, value any, err error) {
	if err != nil {
		fail(w, err.Error())
		return
	}
	output(w, map[string]any{"code": 0, "data": value})
}
func fail(w http.ResponseWriter, message string) {
	output(w, map[string]any{"code": 1, "msg": message})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
