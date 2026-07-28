package employee

import (
	"context"
	"dtcall-rewrite/backend/internal/auth/password"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct {
	store      Store
	authorizer Authorizer
	actor      func(context.Context) (int64, bool)
}
type Option func(*Handler)

func WithAuthorizer(a Authorizer) Option { return func(h *Handler) { h.authorizer = a } }
func WithActor(actor func(context.Context) (int64, bool)) Option {
	return func(h *Handler) { h.actor = actor }
}
func NewHandler(s Store, o ...Option) Handler {
	h := Handler{store: s}
	for _, v := range o {
		v(&h)
	}
	return h
}
func (h Handler) Register(m *http.ServeMux) {
	h.handle(m, "GET /user/admin/list/", "user.view_employee", h.list)
	h.handle(m, "GET /user/admin/", "", h.getDynamic)
	h.handle(m, "POST /user/admin/", "", h.postDynamic)
	h.handle(m, "GET /user/employee/", "", h.getDynamic)
	h.handle(m, "POST /user/employee/", "", h.postDynamic)
	h.handle(m, "GET /user/reward-punishment/", "", h.personnelGet)
	h.handle(m, "POST /user/reward-punishment/", "", h.personnelPost)
	h.handle(m, "GET /user/employee-care/", "", h.personnelGet)
	h.handle(m, "POST /user/employee-care/", "", h.personnelPost)
	h.handle(m, "GET /user/employee-contract/", "", h.personnelGet)
	h.handle(m, "POST /user/employee-contract/", "", h.personnelPost)
}
func (h Handler) handle(m *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.authorizer != nil && permission != "" {
		handler = h.authorizer.Require(permission, handler)
	}
	m.Handle(pattern, handler)
}
func (h Handler) getDynamic(w http.ResponseWriter, r *http.Request) {
	var permission string
	var next http.HandlerFunc
	switch {
	case strings.Contains(r.URL.Path, "/detail/"):
		permission, next = "user.view_employee", h.detail
	case strings.HasSuffix(r.URL.Path, "/file/"):
		permission, next = "user.view_employeefile", h.employeeFile
	case r.URL.Path == "/user/employee/transfer/":
		permission, next = "user.view_employee_transfer", h.transfers
	case r.URL.Path == "/user/employee/dimission/":
		permission, next = "user.view_employee_dimission", h.dimissions
	default:
		http.NotFound(w, r)
		return
	}
	h.authorize(permission, next).ServeHTTP(w, r)
}
func (h Handler) postDynamic(w http.ResponseWriter, r *http.Request) {
	var permission string
	var next http.HandlerFunc
	switch {
	case strings.HasSuffix(r.URL.Path, "/create/"):
		permission, next = "user.add_employee", h.create
	case strings.Contains(r.URL.Path, "/update/"):
		permission, next = "user.change_employee", h.update
	case strings.HasSuffix(r.URL.Path, "/delete/"):
		permission, next = "user.delete_employee", h.deleteMany
	case strings.HasSuffix(r.URL.Path, "/reset-password/"):
		permission, next = "user.change_employee", h.resetPassword
	case strings.HasSuffix(r.URL.Path, "/change-status/"):
		permission, next = "user.change_employee", h.changeStatus
	default:
		http.NotFound(w, r)
		return
	}
	h.authorize(permission, next).ServeHTTP(w, r)
}
func (h Handler) authorize(permission string, next http.HandlerFunc) http.Handler {
	if h.authorizer == nil {
		return next
	}
	return h.authorizer.Require(permission, next)
}
func (h Handler) personnelGet(w http.ResponseWriter, r *http.Request) {
	var permission string
	var next http.HandlerFunc
	switch {
	case strings.HasPrefix(r.URL.Path, "/user/reward-punishment/") && r.URL.Path == "/user/reward-punishment/":
		permission, next = "user.view_reward_punishment", h.rewards
	case strings.HasPrefix(r.URL.Path, "/user/employee-care/") && r.URL.Path == "/user/employee-care/":
		permission, next = "user.view_employee_care", h.cares
	case strings.HasPrefix(r.URL.Path, "/user/employee-contract/") && r.URL.Path == "/user/employee-contract/":
		permission, next = "user.view_employee_contract", h.contracts
	case strings.HasPrefix(r.URL.Path, "/user/employee-contract/"):
		permission, next = "user.view_employee_contract", h.contract
	default:
		http.NotFound(w, r)
		return
	}
	h.authorize(permission, next).ServeHTTP(w, r)
}
func (h Handler) personnelPost(w http.ResponseWriter, r *http.Request) {
	var permission string
	var next http.HandlerFunc
	switch {
	case strings.HasPrefix(r.URL.Path, "/user/reward-punishment/"):
		permission, next = personnelPostAction(r.URL.Path, "/user/reward-punishment/", "user.add_reward_punishment", "user.change_reward_punishment", "user.delete_reward_punishment", h.createReward, h.updateReward, h.deleteReward)
	case strings.HasPrefix(r.URL.Path, "/user/employee-care/"):
		permission, next = personnelPostAction(r.URL.Path, "/user/employee-care/", "user.add_employee_care", "user.change_employee_care", "user.delete_employee_care", h.createCare, h.updateCare, h.deleteCare)
	case strings.HasPrefix(r.URL.Path, "/user/employee-contract/"):
		permission, next = personnelPostAction(r.URL.Path, "/user/employee-contract/", "user.add_employee_contract", "user.change_employee_contract", "user.delete_employee_contract", h.createContract, h.updateContract, h.deleteContract)
	default:
		http.NotFound(w, r)
		return
	}
	if next == nil {
		http.NotFound(w, r)
		return
	}
	h.authorize(permission, next).ServeHTTP(w, r)
}
func personnelPostAction(path, base, add, change, remove string, create, update, delete http.HandlerFunc) (string, http.HandlerFunc) {
	suffix := strings.TrimPrefix(path, base)
	switch {
	case suffix == "add/":
		return add, create
	case strings.HasSuffix(suffix, "/edit/") && pathIDFromPath(suffix) > 0:
		return change, update
	case strings.HasSuffix(suffix, "/delete/") && pathIDFromPath(suffix) > 0:
		return remove, delete
	default:
		return "", nil
	}
}
func pathIDFromPath(path string) int64 {
	for _, part := range strings.Split(strings.Trim(path, "/"), "/") {
		if id, err := strconv.ParseInt(part, 10, 64); err == nil {
			return id
		}
	}
	return 0
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	f := Filter{Page: num(r.URL.Query().Get("page"), 1), Limit: num(r.URL.Query().Get("limit"), 20), Keyword: strings.TrimSpace(r.URL.Query().Get("keyword"))}
	f.DepartmentID, _ = strconv.ParseInt(first(r.URL.Query().Get("department_id"), r.URL.Query().Get("dept_id")), 10, 64)
	if s := r.URL.Query().Get("status"); s != "" {
		v, e := strconv.Atoi(s)
		if e == nil {
			f.Status = &v
		}
	}
	items, count, e := h.store.List(r.Context(), f)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "获取员工列表失败", "count": 0, "data": []any{}})
		return
	}
	data := []map[string]any{}
	for _, v := range items {
		data = append(data, map[string]any{"id": v.ID, "username": v.Username, "name": v.Name, "job_number": v.JobNumber, "mobile": v.Mobile, "email": v.Email, "thumb": first(v.Thumb, "/static/img/user-avatar.png"), "department_name": v.DepartmentName, "position_name": v.PositionName, "type": first(v.Type, "普通员工"), "status": v.Status, "entry_time": day(v.EntryAt), "create_time": stamp(v.CreatedAt), "last_login_time": stamp(v.LastLoginAt)})
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": data})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	v, err := h.store.Get(r.Context(), pathID(r))
	if errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 1, "msg": "员工不存在"})
		return
	}
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取员工信息失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": detailData(v)})
}
func (h Handler) employeeFile(w http.ResponseWriter, r *http.Request) {
	v, err := h.store.EmployeeFile(r.Context(), pathID(r))
	if errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 1, "msg": "员工档案不存在"})
		return
	}
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取员工档案失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": v})
}
func (h Handler) transfers(w http.ResponseWriter, r *http.Request) {
	f := recordFilter(r)
	items, count, err := h.store.Transfers(r.Context(), f)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取调动记录失败", "count": 0, "data": []any{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) dimissions(w http.ResponseWriter, r *http.Request) {
	f := recordFilter(r)
	items, count, err := h.store.Dimissions(r.Context(), f)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取离职记录失败", "count": 0, "data": []any{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) rewards(w http.ResponseWriter, r *http.Request) {
	employeeID, _ := strconv.ParseInt(r.URL.Query().Get("employee_id"), 10, 64)
	items, count, err := h.store.Rewards(r.Context(), RewardFilter{Page: num(r.URL.Query().Get("page"), 1), Limit: num(r.URL.Query().Get("limit"), 20), EmployeeID: employeeID, Type: strings.TrimSpace(r.URL.Query().Get("type"))})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取数据失败", "count": 0, "data": []any{}})
		return
	}
	data := make([]map[string]any, 0, len(items))
	for _, v := range items {
		data = append(data, map[string]any{"id": v.ID, "employee_name": v.EmployeeName, "type": v.Type, "type_display": rewardTypeDisplay(v.Type), "amount": v.Amount, "reason": v.Reason, "created_at": minute(v.CreatedAt), "remark": v.Remarks})
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": data})
}
func (h Handler) cares(w http.ResponseWriter, r *http.Request) {
	f := CareFilter{Page: num(r.URL.Query().Get("page"), 1), Limit: num(r.URL.Query().Get("limit"), 20), EmployeeName: strings.TrimSpace(r.URL.Query().Get("employee_name")), CareType: strings.TrimSpace(r.URL.Query().Get("care_type")), CareDate: strings.TrimSpace(r.URL.Query().Get("care_date")), Month: strings.TrimSpace(r.URL.Query().Get("month"))}
	items, count, err := h.store.Cares(r.Context(), f)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取数据失败", "count": 0, "data": []any{}})
		return
	}
	data := make([]map[string]any, 0, len(items))
	for _, v := range items {
		data = append(data, map[string]any{"id": v.ID, "employee_name": v.EmployeeName, "care_type": v.CareType, "care_type_display": careTypeDisplay(v.CareType), "title": v.Title, "content": v.Content, "care_date": v.CareDate, "amount": v.Amount, "executor_name": v.ExecutorName, "created_at": minute(v.CreatedAt), "remarks": v.Remarks})
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": data})
}
func (h Handler) contracts(w http.ResponseWriter, r *http.Request) {
	employeeID, _ := strconv.ParseInt(r.URL.Query().Get("employee_id"), 10, 64)
	items, count, err := h.store.Contracts(r.Context(), RecordFilter{Page: num(r.URL.Query().Get("page"), 1), Limit: num(r.URL.Query().Get("limit"), 20), EmployeeID: employeeID, Status: strings.TrimSpace(r.URL.Query().Get("status"))})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取员工合同失败", "count": 0, "data": []any{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) contract(w http.ResponseWriter, r *http.Request) {
	v, err := h.store.Contract(r.Context(), pathID(r))
	if errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 1, "msg": "合同不存在"})
		return
	}
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取员工合同失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": v})
}
func (h Handler) createReward(w http.ResponseWriter, r *http.Request) {
	actorID, ok := h.actorID(r.Context())
	if !ok {
		loginExpired(w)
		return
	}
	v, err := parseRewardInput(r, actorID)
	if err != nil {
		legacyErrors(w, "表单验证失败", err)
		return
	}
	created, err := h.store.CreateReward(r.Context(), v)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "奖惩记录创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "奖惩记录创建成功", "data": map[string]any{"id": created.ID}})
}
func (h Handler) updateReward(w http.ResponseWriter, r *http.Request) {
	v, err := parseRewardInput(r, 0)
	if err != nil {
		legacyErrors(w, "修改失败，请检查表单", err)
		return
	}
	if err = h.store.UpdateReward(r.Context(), pathID(r), v); err != nil {
		out(w, map[string]any{"code": 1, "msg": "修改失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "修改成功", "data": map[string]any{"id": pathID(r)}})
}
func (h Handler) deleteReward(w http.ResponseWriter, r *http.Request) {
	if err := h.store.DeleteReward(r.Context(), pathID(r)); errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 1, "msg": "奖罚记录不存在"})
	} else if err != nil {
		out(w, map[string]any{"code": 1, "msg": "奖罚记录删除失败"})
	} else {
		out(w, map[string]any{"code": 0, "msg": "奖罚记录删除成功"})
	}
}
func (h Handler) createCare(w http.ResponseWriter, r *http.Request) {
	actorID, ok := h.actorID(r.Context())
	if !ok {
		loginExpired(w)
		return
	}
	v, err := parseCareInput(r, actorID)
	if err != nil {
		out(w, map[string]any{"success": false, "message": "表单验证失败", "errors": formErrors(err)})
		return
	}
	_, err = h.store.CreateCare(r.Context(), v)
	if err != nil {
		out(w, map[string]any{"success": false, "message": "员工关怀记录创建失败"})
		return
	}
	out(w, map[string]any{"success": true, "message": "员工关怀记录创建成功"})
}
func (h Handler) updateCare(w http.ResponseWriter, r *http.Request) {
	v, err := parseCareInput(r, 0)
	if err != nil {
		legacyErrors(w, "表单验证失败", err)
		return
	}
	if err = h.store.UpdateCare(r.Context(), pathID(r), v); err != nil {
		out(w, map[string]any{"code": 1, "msg": "员工关怀记录更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "员工关怀记录更新成功", "data": map[string]any{"id": pathID(r)}})
}
func (h Handler) deleteCare(w http.ResponseWriter, r *http.Request) {
	if err := h.store.DeleteCare(r.Context(), pathID(r)); errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 1, "msg": "员工关怀记录不存在"})
	} else if err != nil {
		out(w, map[string]any{"code": 1, "msg": "员工关怀记录删除失败"})
	} else {
		out(w, map[string]any{"code": 0, "msg": "员工关怀记录删除成功"})
	}
}
func (h Handler) createContract(w http.ResponseWriter, r *http.Request) {
	v, err := parseContractInput(r)
	if err != nil {
		legacyErrors(w, "表单验证失败", err)
		return
	}
	created, err := h.store.CreateContract(r.Context(), v)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "员工合同创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "员工合同创建成功", "data": map[string]any{"id": created.ID}})
}
func (h Handler) updateContract(w http.ResponseWriter, r *http.Request) {
	v, err := parseContractInput(r)
	if err != nil {
		legacyErrors(w, "表单验证失败", err)
		return
	}
	if err = h.store.UpdateContract(r.Context(), pathID(r), v); err != nil {
		out(w, map[string]any{"code": 1, "msg": "员工合同更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "员工合同更新成功", "data": map[string]any{"id": pathID(r)}})
}
func (h Handler) deleteContract(w http.ResponseWriter, r *http.Request) {
	if err := h.store.DeleteContract(r.Context(), pathID(r)); errors.Is(err, ErrNotFound) {
		out(w, map[string]any{"code": 1, "msg": "合同不存在"})
	} else if err != nil {
		out(w, map[string]any{"code": 1, "msg": "员工合同删除失败"})
	} else {
		out(w, map[string]any{"code": 0, "msg": "员工合同删除成功"})
	}
}
func recordFilter(r *http.Request) RecordFilter {
	employeeID, _ := strconv.ParseInt(r.URL.Query().Get("employee_id"), 10, 64)
	return RecordFilter{Page: num(r.URL.Query().Get("page"), 1), Limit: num(r.URL.Query().Get("limit"), 20), EmployeeID: employeeID, Status: strings.TrimSpace(r.URL.Query().Get("status"))}
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	v, err := parseInput(r, true)
	if err != nil {
		validationError(w, err)
		return
	}
	v.Password, err = password.EncodeDjangoPBKDF2SHA256(v.Password)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "密码加密失败"})
		return
	}
	employee, err := h.store.Create(r.Context(), v)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "员工创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "员工创建成功", "data": map[string]any{"id": employee.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	v, err := parseInput(r, false)
	if err != nil {
		validationError(w, err)
		return
	}
	if v.Password != "" {
		v.Password, err = password.EncodeDjangoPBKDF2SHA256(v.Password)
		if err != nil {
			out(w, map[string]any{"code": 1, "msg": "密码加密失败"})
			return
		}
	}
	if err = h.store.Update(r.Context(), pathID(r), v); err != nil {
		out(w, map[string]any{"code": 1, "msg": "员工信息更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "员工信息更新成功", "data": map[string]any{"id": pathID(r)}})
}
func (h Handler) deleteMany(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	values := append([]string{}, r.Form["ids[]"]...)
	values = append(values, r.Form["ids"]...)
	ids := parseIDs(values)
	if len(ids) == 0 {
		out(w, map[string]any{"code": 1, "msg": "请选择要删除的员工"})
		return
	}
	count, err := h.store.DeleteMany(r.Context(), ids)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": fmt.Sprintf("成功删除 %d 名员工", count), "data": map[string]any{"deleted_count": count}})
}
func (h Handler) resetPassword(w http.ResponseWriter, r *http.Request) {
	plain := r.FormValue("password")
	if strings.TrimSpace(plain) == "" {
		out(w, map[string]any{"code": 1, "msg": "密码不能为空"})
		return
	}
	encoded, err := password.EncodeDjangoPBKDF2SHA256(plain)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "密码加密失败"})
		return
	}
	if err = h.store.ResetPassword(r.Context(), pathID(r), encoded); err != nil {
		out(w, map[string]any{"code": 1, "msg": "密码重置失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "密码重置成功"})
}
func (h Handler) changeStatus(w http.ResponseWriter, r *http.Request) {
	status, err := strconv.Atoi(r.FormValue("status"))
	if err != nil || status < -1 || status > 2 {
		out(w, map[string]any{"code": 1, "msg": "员工状态无效"})
		return
	}
	if err = h.store.SetStatus(r.Context(), pathID(r), status); err != nil {
		out(w, map[string]any{"code": 1, "msg": "状态更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "状态更新成功"})
}
func (h Handler) actorID(ctx context.Context) (int64, bool) {
	if h.actor == nil {
		return 0, false
	}
	id, ok := h.actor(ctx)
	return id, ok && id > 0
}
func loginExpired(w http.ResponseWriter) {
	out(w, map[string]any{"code": 401, "msg": "登录已过期，请重新登录", "data": map[string]any{"redirect_url": "/user/login/"}})
}
func parseRewardInput(r *http.Request, executorID int64) (RewardInput, error) {
	_ = r.ParseForm()
	v := RewardInput{Type: strings.TrimSpace(r.FormValue("type")), Level: strings.TrimSpace(r.FormValue("level")), Title: strings.TrimSpace(r.FormValue("title")), Reason: strings.TrimSpace(r.FormValue("reason")), Amount: strings.TrimSpace(r.FormValue("amount")), EffectiveDate: strings.TrimSpace(r.FormValue("effective_date")), Remarks: strings.TrimSpace(r.FormValue("remarks")), ExecutorID: executorID}
	v.EmployeeID, _ = strconv.ParseInt(r.FormValue("employee"), 10, 64)
	if v.EmployeeID <= 0 || v.Title == "" || v.Reason == "" || !oneOf(v.Type, "reward", "punishment") || !oneOf(v.Level, "verbal", "written", "monetary", "promotion", "demotion", "dismissal") || !validDate(v.EffectiveDate) || !validAmount(v.Amount) || (executorID > 0 && v.ExecutorID <= 0) {
		return RewardInput{}, errors.New("奖惩记录字段无效")
	}
	return v, nil
}
func parseCareInput(r *http.Request, executorID int64) (CareInput, error) {
	_ = r.ParseForm()
	v := CareInput{CareType: strings.TrimSpace(r.FormValue("care_type")), Title: strings.TrimSpace(r.FormValue("title")), Content: strings.TrimSpace(r.FormValue("content")), CareDate: strings.TrimSpace(r.FormValue("care_date")), Amount: strings.TrimSpace(r.FormValue("amount")), Remarks: strings.TrimSpace(r.FormValue("remarks")), ExecutorID: executorID}
	v.EmployeeID, _ = strconv.ParseInt(r.FormValue("employee"), 10, 64)
	if v.EmployeeID <= 0 || v.Title == "" || v.Content == "" || !oneOf(v.CareType, "birthday", "holiday", "illness", "family", "achievement", "other") || !validDate(v.CareDate) || !validAmount(v.Amount) || (executorID > 0 && v.ExecutorID <= 0) {
		return CareInput{}, errors.New("员工关怀字段无效")
	}
	return v, nil
}
func parseContractInput(r *http.Request) (ContractInput, error) {
	_ = r.ParseForm()
	v := ContractInput{ContractType: strings.TrimSpace(r.FormValue("contract_type")), ContractNumber: strings.TrimSpace(r.FormValue("contract_number")), StartDate: strings.TrimSpace(r.FormValue("start_date")), EndDate: strings.TrimSpace(r.FormValue("end_date")), Salary: strings.TrimSpace(r.FormValue("salary")), Position: strings.TrimSpace(r.FormValue("position")), Remarks: strings.TrimSpace(r.FormValue("remarks"))}
	v.EmployeeID, _ = strconv.ParseInt(r.FormValue("employee"), 10, 64)
	v.DepartmentID, _ = strconv.ParseInt(r.FormValue("department"), 10, 64)
	if v.EmployeeID <= 0 || v.DepartmentID <= 0 || v.ContractNumber == "" || v.Position == "" || !oneOf(v.ContractType, "fixed", "unfixed", "project", "intern") || !validDate(v.StartDate) || !validDate(v.EndDate) || !validAmount(v.Salary) || v.Salary == "" {
		return ContractInput{}, errors.New("员工合同字段无效")
	}
	return v, nil
}
func validDate(value string) bool {
	_, err := time.Parse("2006-01-02", value)
	return err == nil
}
func validAmount(value string) bool {
	if value == "" {
		return true
	}
	_, err := strconv.ParseFloat(value, 64)
	return err == nil
}
func oneOf(value string, choices ...string) bool {
	for _, choice := range choices {
		if value == choice {
			return true
		}
	}
	return false
}
func formErrors(err error) map[string][]string { return map[string][]string{"__all__": {err.Error()}} }
func legacyErrors(w http.ResponseWriter, msg string, err error) {
	out(w, map[string]any{"code": 1, "msg": msg, "errors": formErrors(err)})
}
func rewardTypeDisplay(value string) string {
	if value == "reward" {
		return "奖励"
	}
	if value == "punishment" {
		return "惩罚"
	}
	return ""
}
func careTypeDisplay(value string) string {
	labels := map[string]string{"birthday": "生日关怀", "holiday": "节日关怀", "illness": "生病慰问", "family": "家庭关怀", "achievement": "成就祝贺", "other": "其他"}
	return labels[value]
}
func parseInput(r *http.Request, requirePassword bool) (Input, error) {
	_ = r.ParseForm()
	v := Input{
		Username: strings.TrimSpace(r.FormValue("username")), Password: r.FormValue("password"), Name: strings.TrimSpace(r.FormValue("name")),
		Email: strings.TrimSpace(r.FormValue("email")), Mobile: strings.TrimSpace(r.FormValue("mobile")), Thumb: strings.TrimSpace(r.FormValue("thumb")),
		PositionName: strings.TrimSpace(r.FormValue("position_name")), Type: strings.TrimSpace(r.FormValue("type")), JobNumber: strings.TrimSpace(r.FormValue("job_number")), SipAccount: strings.TrimSpace(r.FormValue("sip_account")),
		SipPassword: r.FormValue("sip_password"), Remark: strings.TrimSpace(r.FormValue("desc")),
	}
	v.DepartmentID, _ = strconv.ParseInt(r.FormValue("did"), 10, 64)
	v.ManagerID, _ = strconv.ParseInt(r.FormValue("pid"), 10, 64)
	v.PositionID, _ = strconv.ParseInt(r.FormValue("position_id"), 10, 64)
	v.Sex, _ = strconv.Atoi(r.FormValue("sex"))
	v.Status, _ = strconv.Atoi(r.FormValue("status"))
	v.SecondaryDepartmentIDs = parseIDs(append(r.Form["secondary_departments"], r.Form["secondary_departments[]"]...))
	entry := strings.TrimSpace(r.FormValue("entry_time"))
	if unixSeconds, err := strconv.ParseInt(entry, 10, 64); err == nil && unixSeconds > 0 {
		v.EntryAt = time.Unix(unixSeconds, 0)
	} else {
		v.EntryAt, _ = time.ParseInLocation("2006-01-02", entry, time.Local)
	}
	switch {
	case v.Username == "":
		return Input{}, errors.New("登录账号不能为空")
	case requirePassword && v.Password == "":
		return Input{}, errors.New("密码不能为空")
	case v.Name == "":
		return Input{}, errors.New("员工姓名不能为空")
	case v.Mobile == "":
		return Input{}, errors.New("手机号码不能为空")
	case v.DepartmentID <= 0:
		return Input{}, errors.New("主部门不能为空")
	case v.PositionID <= 0:
		return Input{}, errors.New("岗位职称不能为空")
	case v.Type == "":
		return Input{}, errors.New("员工类型不能为空")
	case v.EntryAt.IsZero():
		return Input{}, errors.New("入职日期无效")
	case v.Status < -1 || v.Status > 2:
		return Input{}, errors.New("员工状态无效")
	}
	return v, nil
}
func parseIDs(values []string) []int64 {
	ids, seen := []int64{}, map[int64]struct{}{}
	for _, value := range values {
		for _, part := range strings.Split(value, ",") {
			id, err := strconv.ParseInt(strings.TrimSpace(part), 10, 64)
			if err != nil || id <= 0 {
				continue
			}
			if _, ok := seen[id]; ok {
				continue
			}
			seen[id] = struct{}{}
			ids = append(ids, id)
		}
	}
	return ids
}
func pathID(r *http.Request) int64 {
	for _, part := range strings.Split(strings.Trim(r.URL.Path, "/"), "/") {
		if id, err := strconv.ParseInt(part, 10, 64); err == nil {
			return id
		}
	}
	return 0
}
func detailData(v Employee) map[string]any {
	return map[string]any{
		"id": v.ID, "username": v.Username, "name": v.Name, "job_number": v.JobNumber, "mobile": v.Mobile, "email": v.Email,
		"thumb": v.Thumb, "did": v.DepartmentID, "department_name": v.DepartmentName, "pid": v.ManagerID, "position_id": v.PositionID,
		"position_name": v.PositionName, "type": v.Type, "sex": v.Sex, "status": v.Status, "entry_time": day(v.EntryAt),
		"sip_account": v.SipAccount, "sip_password": v.SipPassword, "desc": v.Remark, "secondary_departments": v.SecondaryDepartmentIDs,
	}
}
func validationError(w http.ResponseWriter, err error) {
	out(w, map[string]any{"code": 1, "msg": "表单验证失败", "form_errors": map[string][]string{"__all__": {err.Error()}}})
}
func num(s string, d int) int {
	v, e := strconv.Atoi(s)
	if e != nil || v < 1 {
		return d
	}
	return v
}
func first(a, b string) string {
	if a != "" {
		return a
	}
	return b
}
func day(t time.Time) string {
	if t.IsZero() {
		return ""
	}
	return t.Format("2006-01-02")
}
func stamp(t time.Time) string {
	if t.IsZero() {
		return ""
	}
	return t.Format("2006-01-02 15:04:05")
}
func minute(t time.Time) string {
	if t.IsZero() {
		return ""
	}
	return t.Format("2006-01-02 15:04")
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
