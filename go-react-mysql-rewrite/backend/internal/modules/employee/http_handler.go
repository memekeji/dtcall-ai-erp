package employee

import (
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
}
type Option func(*Handler)

func WithAuthorizer(a Authorizer) Option { return func(h *Handler) { h.authorizer = a } }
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
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
