package department

import (
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct {
	store      Store
	authorizer Authorizer
}
type Option func(*Handler)

func WithAuthorizer(a Authorizer) Option { return func(h *Handler) { h.authorizer = a } }
func NewHandler(s Store, o ...Option) Handler {
	h := Handler{store: s}
	for _, x := range o {
		x(&h)
	}
	return h
}
func (h Handler) Register(m *http.ServeMux) {
	h.handle(m, "GET /system/department/department-list-api/", "department.view_department", h.list)
	h.handle(m, "GET /system/department/department-tree-api/", "department.view_department", h.tree)
	h.handle(m, "POST /system/department/generate_code/", "department.view_department", h.generateCode)
	h.handle(m, "GET /system/department/get_managers/", "department.view_department", h.managers)
	h.handle(m, "GET /system/department/manager-phone/", "department.view_department", h.managerPhone)
	h.handle(m, "GET /system/department/", "department.view_department", h.getDynamic)
	h.handle(m, "POST /system/department/add/", "department.add_department", h.create)
	h.handle(m, "POST /system/department/", "", h.postDynamic)
}
func (h Handler) generateCode(w http.ResponseWriter, r *http.Request) {
	var input struct {
		Name     string `json:"name"`
		ParentID int64  `json:"pid"`
	}
	_ = json.NewDecoder(r.Body).Decode(&input)
	if strings.TrimSpace(input.Name) == "" {
		out(w, map[string]any{"code": 1, "msg": "部门名称不能为空"})
		return
	}
	items, err := h.store.List(r.Context())
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "生成失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"code": nextDepartmentCode(items, input.ParentID)}})
}
func (h Handler) managers(w http.ResponseWriter, r *http.Request) {
	pid, _ := strconv.ParseInt(r.URL.Query().Get("pid"), 10, 64)
	items, err := h.store.Managers(r.Context(), pid)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取负责人失败"})
		return
	}
	data := []map[string]any{}
	for _, v := range items {
		data = append(data, map[string]any{"id": v.ID, "name": first(v.Name, v.Username)})
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": data})
}
func (h Handler) managerPhone(w http.ResponseWriter, r *http.Request) {
	id, _ := strconv.ParseInt(r.URL.Query().Get("manager_id"), 10, 64)
	if id <= 0 {
		out(w, map[string]any{"code": 1, "msg": "负责人ID不能为空"})
		return
	}
	phone, err := h.store.ManagerPhone(r.Context(), id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "负责人不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": phone})
}
func (h Handler) getDynamic(w http.ResponseWriter, r *http.Request) {
	if strings.HasSuffix(r.URL.Path, "/employees/") {
		h.employees(w, r)
		return
	}
	http.NotFound(w, r)
}
func (h Handler) postDynamic(w http.ResponseWriter, r *http.Request) {
	var permission string
	var next http.HandlerFunc
	switch {
	case strings.HasSuffix(r.URL.Path, "/update/"):
		permission, next = "department.change_department", h.update
	case strings.HasSuffix(r.URL.Path, "/delete/"):
		permission, next = "department.delete_department", h.delete
	case strings.HasSuffix(r.URL.Path, "/change_status/"):
		permission, next = "department.change_department", h.status
	default:
		http.NotFound(w, r)
		return
	}
	if h.authorizer != nil {
		h.authorizer.Require(permission, next).ServeHTTP(w, r)
		return
	}
	next.ServeHTTP(w, r)
}
func (h Handler) handle(m *http.ServeMux, p, perm string, f http.HandlerFunc) {
	var x http.Handler = f
	if h.authorizer != nil && perm != "" {
		x = h.authorizer.Require(perm, x)
	}
	m.Handle(p, x)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, e := h.store.List(r.Context())
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "获取部门列表失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": listData(items)})
}
func (h Handler) tree(w http.ResponseWriter, r *http.Request) {
	items, e := h.store.List(r.Context())
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "获取部门树失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": treeData(items, 0)})
}
func (h Handler) employees(w http.ResponseWriter, r *http.Request) {
	items, e := h.store.Employees(r.Context(), id(r))
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "获取员工列表失败"})
		return
	}
	data := []map[string]any{}
	for _, v := range items {
		data = append(data, map[string]any{"id": v.ID, "name": first(v.Name, v.Username), "username": v.Username, "mobile": v.Mobile, "position_name": v.PositionName, "job_number": v.JobNumber})
	}
	out(w, map[string]any{"code": 0, "data": data})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	v, ok := input(r)
	if !ok {
		out(w, map[string]any{"code": 1, "msg": "部门名称不能为空"})
		return
	}
	_, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "保存成功"})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	v, ok := input(r)
	if !ok {
		out(w, map[string]any{"code": 1, "msg": "部门名称不能为空"})
		return
	}
	if e := h.store.Update(r.Context(), id(r), v); e != nil {
		out(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "保存成功"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	yes, e := h.store.HasChildren(r.Context(), id(r))
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "部门不存在"})
		return
	}
	if yes {
		out(w, map[string]any{"code": 1, "msg": "该部门下有子部门，无法删除"})
		return
	}
	if e = h.store.Delete(r.Context(), id(r)); e != nil {
		out(w, map[string]any{"code": 1, "msg": "删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func (h Handler) status(w http.ResponseWriter, r *http.Request) {
	v, e := strconv.Atoi(r.FormValue("status"))
	if e != nil || v < 0 || v > 1 {
		out(w, map[string]any{"code": 1, "msg": "状态值只能是0或1"})
		return
	}
	if e = h.store.SetStatus(r.Context(), id(r), v); e != nil {
		out(w, map[string]any{"code": 1, "msg": "操作失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "操作成功"})
}
func input(r *http.Request) (Input, bool) {
	name := strings.TrimSpace(r.FormValue("name"))
	pid, _ := strconv.ParseInt(r.FormValue("pid"), 10, 64)
	mid, _ := strconv.ParseInt(r.FormValue("manager"), 10, 64)
	sort, _ := strconv.Atoi(r.FormValue("sort"))
	status := 1
	if r.FormValue("status") == "0" {
		status = 0
	}
	return Input{Name: name, Code: r.FormValue("code"), Phone: r.FormValue("phone"), Remark: r.FormValue("remark"), ParentID: pid, ManagerID: mid, Sort: sort, Status: status}, name != ""
}
func id(r *http.Request) int64 {
	value := r.PathValue("id")
	if value == "" {
		parts := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
		if len(parts) >= 3 {
			value = parts[2]
		}
	}
	v, _ := strconv.ParseInt(value, 10, 64)
	return v
}
func first(a, b string) string {
	if a != "" {
		return a
	}
	return b
}
func listData(items []Department) []map[string]any {
	by := map[int64]Department{}
	for _, v := range items {
		by[v.ID] = v
	}
	out := []map[string]any{}
	for _, v := range items {
		parent := ""
		level := 1
		if v.ParentID > 0 {
			parent = by[v.ParentID].Name
			level = by[v.ParentID].Level + 2
			if v.Level > 0 {
				level = v.Level + 1
			}
		}
		roles := splitRoles(v.RolesCSV)
		out = append(out, map[string]any{"id": v.ID, "name": v.Name, "parent_id": v.ParentID, "parent_name": parent, "leader_name": v.LeaderName, "leader_phone": v.LeaderPhone, "sort": v.Sort, "status": v.Status, "code": v.Code, "phone": v.Phone, "is_active": v.Active, "level": level, "roles": roles, "role_count": len(roles)})
	}
	return out
}
func treeData(items []Department, parent int64) []map[string]any {
	out := []map[string]any{}
	for _, v := range items {
		if v.ParentID == parent {
			out = append(out, map[string]any{"id": v.ID, "title": v.Name, "name": v.Name, "children": treeData(items, v.ID)})
		}
	}
	return out
}
func nextDepartmentCode(items []Department, parentID int64) string {
	if parentID == 0 {
		codes := []string{}
		for _, v := range items {
			if v.ParentID == 0 {
				codes = append(codes, v.Code)
			}
		}
		return nextTopLevelCode(codes)
	}
	parent := ""
	codes := []string{}
	for _, v := range items {
		if v.ID == parentID {
			parent = v.Code
		}
		if v.ParentID == parentID {
			codes = append(codes, v.Code)
		}
	}
	if parent == "" {
		return fmt.Sprintf("D%03d001", parentID)
	}
	return nextChildCode(parent, codes)
}
func splitRoles(value string) []string {
	if strings.TrimSpace(value) == "" {
		return []string{}
	}
	roles := []string{}
	for _, role := range strings.Split(value, ",") {
		if role = strings.TrimSpace(role); role != "" {
			roles = append(roles, role)
		}
	}
	return roles
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
