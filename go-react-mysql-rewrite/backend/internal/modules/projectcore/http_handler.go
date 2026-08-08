package projectcore

import (
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

var projectUploadExtensions = map[string]bool{".doc": true, ".docx": true, ".pdf": true, ".txt": true, ".xls": true, ".xlsx": true, ".ppt": true, ".pptx": true, ".zip": true, ".rar": true}
var projectOnlyOfficeExtensions = map[string]bool{".doc": true, ".docx": true, ".xls": true, ".xlsx": true, ".ppt": true, ".pptx": true}

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /project/", "project.view_project", h.read)
	h.handle(mux, "GET /project/detail/{id}/", "project.view_project", h.detail)
	h.handle(mux, "GET /project/api/{projectID}/steps/", "project.view_project", h.listSteps)
	h.handle(mux, "POST /project/api/{projectID}/steps/", "project.change_project", h.createStep)
	h.handle(mux, "PUT /project/api/steps/{id}/", "project.change_project", h.updateStep)
	h.handle(mux, "DELETE /project/api/steps/{id}/", "project.change_project", h.deleteStep)
	h.handle(mux, "GET /project/api/{projectID}/documents/", "project.view_project", h.listDocuments)
	h.handle(mux, "POST /project/api/{projectID}/documents/", "project.change_project", h.createDocument)
	h.handle(mux, "PUT /project/api/documents/{id}/", "project.change_project", h.updateDocument)
	h.handle(mux, "DELETE /project/api/documents/{id}/", "project.change_project", h.deleteDocument)
	h.handle(mux, "POST /project/document/upload/", "project.change_project", h.uploadDocument)
	h.handle(mux, "GET /project/document/onlyoffice/config/{id}/", "project.view_project", h.onlyOfficeConfig)
	mux.HandleFunc("POST /project/", h.mutate)
}
func (h Handler) onlyOfficeConfig(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "文档参数无效"})
		return
	}
	document, err := h.store.GetDocument(r.Context(), userID, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "文档不存在或无权访问"})
		return
	}
	ext := strings.ToLower(filepath.Ext(document.FilePath))
	if !projectOnlyOfficeExtensions[ext] {
		out(w, map[string]any{"code": 1, "msg": "不支持的文件格式"})
		return
	}
	base := strings.TrimSuffix(strings.TrimSpace(os.Getenv("DTCALL_PUBLIC_BASE_URL")), "/")
	url := base + "/uploads/" + strings.TrimPrefix(document.FilePath, "/")
	out(w, map[string]any{"code": 0, "data": map[string]any{"document": map[string]any{"title": document.Title, "fileType": strings.TrimPrefix(ext, "."), "key": fmt.Sprintf("project-%d-%s", document.ID, document.UpdateTime), "url": url}, "editorConfig": map[string]any{"mode": "edit", "user": map[string]any{"id": strconv.FormatInt(userID, 10)}}}})
}
func (h Handler) uploadDocument(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err := r.ParseMultipartForm(50 << 20); err != nil {
		out(w, map[string]any{"code": 1, "msg": "上传数据错误"})
		return
	}
	_, header, err := r.FormFile("file")
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "请选择上传文件"})
		return
	}
	defer func() { _ = r.MultipartForm.RemoveAll() }()
	name := strings.TrimSpace(header.Filename)
	ext := strings.ToLower(filepath.Ext(name))
	if header.Size > 50<<20 {
		out(w, map[string]any{"code": 1, "msg": "文件大小不能超过50MB"})
		return
	}
	if !projectUploadExtensions[ext] {
		out(w, map[string]any{"code": 1, "msg": "不支持的文件格式"})
		return
	}
	path := "documents/" + strconv.FormatInt(time.Now().UnixNano(), 10) + ext
	out(w, map[string]any{"code": 0, "msg": "文件上传成功", "data": map[string]any{"file_path": path, "file_url": "/uploads/" + path, "original_name": name, "file_size": header.Size, "onlyoffice_supported": projectOnlyOfficeExtensions[ext]}})
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, handler)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) read(w http.ResponseWriter, r *http.Request) {
	if strings.Trim(strings.TrimPrefix(r.URL.Path, "/project/"), "/") != "datalist" {
		out(w, map[string]any{"code": 1, "msg": "项目不存在"})
		return
	}
	userID, ok := h.user(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("keywords")), Status: intQuery(r, "status"), CategoryID: idQuery(r, "category_id"), ManagerID: idQuery(r, "manager_id"), CustomerID: idQuery(r, "customer_id"), Page: positiveQuery(r, "page", 1), Limit: positiveQuery(r, "limit", 20)}
	items, count, err := h.store.List(r.Context(), userID, filter)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取项目失败", "count": 0, "data": []Project{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := detailRouteID(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if !validID {
		out(w, map[string]any{"code": 1, "msg": "项目参数错误"})
		return
	}
	item, members, err := h.store.Detail(r.Context(), userID, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目不存在或无访问权限"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"project": item, "members": members}})
}

func (h Handler) listSteps(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期", "data": []ProjectStep{}})
		return
	}
	items, err := h.store.ListSteps(r.Context(), userID, projectID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取项目阶段失败", "data": []ProjectStep{}})
		return
	}
	out(w, map[string]any{"code": 0, "data": items})
}
func (h Handler) createStep(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	var input StepInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validStep(input) {
		out(w, map[string]any{"code": 1, "msg": "项目阶段参数无效"})
		return
	}
	item, err := h.store.CreateStep(r.Context(), userID, projectID, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目阶段创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) updateStep(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	var input StepInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validStep(input) {
		out(w, map[string]any{"code": 1, "msg": "项目阶段参数无效"})
		return
	}
	item, err := h.store.UpdateStep(r.Context(), userID, id, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目阶段更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) deleteStep(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	if !ok || h.store.DeleteStep(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "项目阶段删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目阶段已删除"})
}
func (h Handler) listDocuments(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期", "data": []ProjectDocument{}})
		return
	}
	items, err := h.store.ListDocuments(r.Context(), userID, projectID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取项目文档失败", "data": []ProjectDocument{}})
		return
	}
	out(w, map[string]any{"code": 0, "data": items})
}
func (h Handler) createDocument(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	var input DocumentInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validDocument(input) {
		out(w, map[string]any{"code": 1, "msg": "项目文档参数无效"})
		return
	}
	item, err := h.store.CreateDocument(r.Context(), userID, projectID, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目文档创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) updateDocument(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	var input DocumentInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validDocument(input) {
		out(w, map[string]any{"code": 1, "msg": "项目文档参数无效"})
		return
	}
	item, err := h.store.UpdateDocument(r.Context(), userID, id, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目文档更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) deleteDocument(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	if !ok || h.store.DeleteDocument(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "项目文档删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目文档已删除"})
}
func (h Handler) resourceIDs(r *http.Request, name string) (int64, int64, bool) {
	userID, ok := h.user(r)
	if !ok {
		return 0, 0, false
	}
	id, err := strconv.ParseInt(r.PathValue(name), 10, 64)
	return userID, id, err == nil && id > 0
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/project/"), "/"), "/")
	var next http.HandlerFunc
	permission := ""
	switch {
	case len(parts) == 1 && parts[0] == "add":
		next, permission = h.create, "project.add_project"
	case len(parts) == 2 && parts[1] == "edit":
		next, permission = h.update, "project.change_project"
	case len(parts) == 2 && parts[1] == "delete":
		next, permission = h.delete, "project.delete_project"
	default:
		http.NotFound(w, r)
		return
	}
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, handler)
	}
	handler.ServeHTTP(w, r)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	input, message := input(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), userID, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目创建成功", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := routeID(r)
	input, message := input(r)
	if !ok || !validID || message != "" {
		out(w, map[string]any{"code": 1, "msg": "项目参数错误"})
		return
	}
	if err := h.store.Update(r.Context(), userID, id, input); err != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限编辑此项目"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目更新成功"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := routeID(r)
	if !ok || !validID || h.store.Delete(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限删除此项目"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目删除成功"})
}
func input(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	v := Input{Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), Description: strings.TrimSpace(r.FormValue("description")), CategoryID: formID(r, "category_id"), CustomerID: formID(r, "customer_id"), ManagerID: formID(r, "manager_id"), DepartmentID: formID(r, "department_id"), StartDate: r.FormValue("start_date"), EndDate: r.FormValue("end_date"), Budget: decimal(r.FormValue("budget")), ActualCost: decimal(r.FormValue("actual_cost")), Priority: formInt(r, "priority"), Status: formInt(r, "status"), Progress: formInt(r, "progress"), MemberIDs: memberIDs(r.FormValue("participant_ids"))}
	if v.Budget == "" {
		v.Budget = "0"
	}
	if v.ActualCost == "" {
		v.ActualCost = "0"
	}
	if v.Name == "" || v.Code == "" || v.CustomerID < 1 || !validDate(v.StartDate) || !validDate(v.EndDate) || v.EndDate < v.StartDate || v.Budget == "" || v.ActualCost == "" || v.Priority < 1 || v.Priority > 4 || v.Status < 1 || v.Status > 5 || v.Progress < 0 || v.Progress > 100 {
		return Input{}, "请填写所有必填字段"
	}
	return v, ""
}
func decimal(value string) string {
	if _, err := strconv.ParseFloat(value, 64); err != nil || strings.HasPrefix(value, "-") {
		return ""
	}
	return value
}
func validDate(value string) bool { _, err := time.Parse("2006-01-02", value); return err == nil }
func memberIDs(value string) []int64 {
	var ids []int64
	for _, raw := range strings.Split(value, ",") {
		if id, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64); err == nil && id > 0 {
			ids = append(ids, id)
		}
	}
	return ids
}
func formID(r *http.Request, name string) int64 {
	value, _ := strconv.ParseInt(r.FormValue(name), 10, 64)
	return value
}
func formInt(r *http.Request, name string) int {
	value, _ := strconv.Atoi(r.FormValue(name))
	return value
}
func intQuery(r *http.Request, name string) int {
	value, _ := strconv.Atoi(r.URL.Query().Get(name))
	return value
}
func idQuery(r *http.Request, name string) int64 {
	value, _ := strconv.ParseInt(r.URL.Query().Get(name), 10, 64)
	return value
}
func positiveQuery(r *http.Request, name string, fallback int) int {
	value := intQuery(r, name)
	if value < 1 {
		return fallback
	}
	return value
}
func routeID(r *http.Request) (int64, bool) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/project/"), "/"), "/")
	if len(parts) != 2 {
		return 0, false
	}
	value, err := strconv.ParseInt(parts[0], 10, 64)
	return value, err == nil && value > 0
}
func detailRouteID(r *http.Request) (int64, bool) {
	value, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return value, err == nil && value > 0
}
func out(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
