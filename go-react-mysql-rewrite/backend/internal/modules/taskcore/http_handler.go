package taskcore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /task/", "task.view_task", h.readRoute)
	h.handle(mux, "GET /task/workhour/datalist/", "task.view_workhour", h.listWorkHours)
	mux.HandleFunc("POST /task/", h.mutate)
}

func (h Handler) readRoute(w http.ResponseWriter, r *http.Request) {
	path := strings.Trim(strings.TrimPrefix(r.URL.Path, "/task/"), "/")
	parts := strings.Split(path, "/")
	if len(parts) == 1 && parts[0] == "datalist" {
		h.listTasks(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "detail" {
		h.detailTaskID(w, r, parts[0])
		return
	}
	taskOut(w, map[string]any{"code": 1, "msg": "任务不存在"})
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
func (h Handler) listTasks(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		taskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	filter := TaskFilter{Status: intQuery(r, "status"), Priority: intQuery(r, "priority"), ProjectID: idQuery(r, "project_id"), AssigneeID: idQuery(r, "assignee_id"), Search: strings.TrimSpace(r.URL.Query().Get("keywords")), Tab: r.URL.Query().Get("tab"), Page: positiveQuery(r, "page", 1), Limit: positiveQuery(r, "limit", 20)}
	items, total, err := h.store.ListTasks(r.Context(), user, filter)
	if err != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "获取数据失败", "count": 0, "data": []Task{}})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "success", "count": total, "data": items})
}
func (h Handler) detailTask(w http.ResponseWriter, r *http.Request) {
	h.detailTaskID(w, r, r.PathValue("id"))
}
func (h Handler) detailTaskID(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	id, err := strconv.ParseInt(rawID, 10, 64)
	validID := err == nil && id > 0
	if !ok || !validID {
		taskOut(w, map[string]any{"code": 1, "msg": "任务不存在"})
		return
	}
	item, err := h.store.DetailTask(r.Context(), user, id)
	if err != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "没有权限查看此任务"})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "success", "data": item})
}
func (h Handler) listWorkHours(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		taskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	filter := WorkHourFilter{TaskID: idQuery(r, "task_id"), UserID: idQuery(r, "user_id"), StartDate: r.URL.Query().Get("start_date"), EndDate: r.URL.Query().Get("end_date"), Page: positiveQuery(r, "page", 1), Limit: positiveQuery(r, "limit", 20)}
	items, total, err := h.store.ListWorkHours(r.Context(), user, filter)
	if err != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "获取数据失败", "count": 0, "data": []WorkHour{}})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "success", "count": total, "data": items})
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	path := strings.Trim(strings.TrimPrefix(r.URL.Path, "/task/"), "/")
	parts := strings.Split(path, "/")
	var next http.HandlerFunc
	permission := ""
	switch {
	case len(parts) == 1 && parts[0] == "add":
		next, permission = h.createTask, "task.add_task"
	case len(parts) == 2 && parts[1] == "edit":
		next, permission = h.updateTask, "task.change_task"
	case len(parts) == 2 && parts[1] == "delete":
		next, permission = h.deleteTask, "task.delete_task"
	case len(parts) == 2 && parts[0] == "workhour" && parts[1] == "add":
		next, permission = h.createWorkHour, "task.add_workhour"
	case len(parts) == 3 && parts[0] == "workhour" && parts[2] == "edit":
		next, permission = h.updateWorkHour, "task.change_workhour"
	case len(parts) == 3 && parts[0] == "workhour" && parts[2] == "delete":
		next, permission = h.deleteWorkHour, "task.delete_workhour"
	default:
		taskOut(w, map[string]any{"code": 1, "msg": "请求不存在"})
		return
	}
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, handler)
	}
	handler.ServeHTTP(w, r)
}
func (h Handler) createTask(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	input, msg := parseTask(r)
	if !ok {
		taskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if msg != "" {
		taskOut(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	item, err := h.store.CreateTask(r.Context(), user, input)
	if err != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "创建失败"})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "任务创建成功", "data": map[string]any{"id": item.ID}})
}
func (h Handler) updateTask(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	id, validID := routeID(r, 0)
	input, msg := parseTask(r)
	if !ok || !validID || msg != "" {
		taskOut(w, map[string]any{"code": 1, "msg": "任务参数错误"})
		return
	}
	if h.store.UpdateTask(r.Context(), user, id, input) != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "没有权限编辑此任务"})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "任务更新成功"})
}
func (h Handler) deleteTask(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	id, validID := routeID(r, 0)
	if !ok || !validID || h.store.DeleteTask(r.Context(), user, id) != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "没有权限删除此任务"})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "任务删除成功"})
}
func (h Handler) createWorkHour(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	input, msg := parseWorkHour(r, user)
	if !ok {
		taskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if msg != "" {
		taskOut(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	item, err := h.store.CreateWorkHour(r.Context(), user, input)
	if err != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "创建失败"})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "工时记录创建成功", "data": map[string]any{"id": item.ID}})
}
func (h Handler) updateWorkHour(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	id, validID := routeID(r, 1)
	input, msg := parseWorkHour(r, user)
	if !ok || !validID || msg != "" {
		taskOut(w, map[string]any{"code": 1, "msg": "工时参数错误"})
		return
	}
	if h.store.UpdateWorkHour(r.Context(), user, id, input) != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "没有权限编辑此工时记录"})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "工时记录更新成功"})
}
func (h Handler) deleteWorkHour(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	id, validID := routeID(r, 1)
	if !ok || !validID || h.store.DeleteWorkHour(r.Context(), user, id) != nil {
		taskOut(w, map[string]any{"code": 1, "msg": "没有权限删除此工时记录"})
		return
	}
	taskOut(w, map[string]any{"code": 0, "msg": "工时记录删除成功"})
}
func parseTask(r *http.Request) (TaskInput, string) {
	_ = r.ParseForm()
	input := TaskInput{Title: strings.TrimSpace(r.FormValue("title")), Description: strings.TrimSpace(r.FormValue("description")), ProjectID: formID(r, "project_id"), AssigneeID: formID(r, "assignee_id"), StartDate: r.FormValue("start_date"), EndDate: r.FormValue("end_date"), EstimatedHours: formFloat(r, "estimated_hours"), Priority: formInt(r, "priority"), Status: formInt(r, "status"), Progress: formInt(r, "progress"), ParticipantIDs: participantIDs(r.FormValue("participant_ids"))}
	if input.Title == "" || !validDate(input.StartDate) || !validDate(input.EndDate) || input.EndDate < input.StartDate || input.EstimatedHours < 0 || input.Priority < 1 || input.Priority > 4 || input.Status < 1 || input.Status > 5 || input.Progress < 0 || input.Progress > 100 {
		return TaskInput{}, "请填写标题、开始日期和结束日期"
	}
	return input, ""
}
func parseWorkHour(r *http.Request, user int64) (WorkHourInput, string) {
	_ = r.ParseForm()
	input := WorkHourInput{TaskID: formID(r, "task_id"), UserID: formID(r, "user_id"), WorkDate: r.FormValue("work_date"), Hours: formFloat(r, "hours"), Description: strings.TrimSpace(r.FormValue("description"))}
	if input.UserID == 0 {
		input.UserID = user
	}
	if input.TaskID < 1 || !validDate(input.WorkDate) || input.Hours <= 0 {
		return WorkHourInput{}, "请填写任务、工作日期和工作时长"
	}
	return input, ""
}
func participantIDs(value string) []int64 {
	var ids []int64
	for _, raw := range strings.Split(value, ",") {
		if id, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64); err == nil && id > 0 {
			ids = append(ids, id)
		}
	}
	return ids
}
func validDate(value string) bool { _, err := time.Parse("2006-01-02", value); return err == nil }
func formID(r *http.Request, name string) int64 {
	value, _ := strconv.ParseInt(r.FormValue(name), 10, 64)
	return value
}
func formInt(r *http.Request, name string) int {
	value, _ := strconv.Atoi(r.FormValue(name))
	return value
}
func formFloat(r *http.Request, name string) float64 {
	value, _ := strconv.ParseFloat(r.FormValue(name), 64)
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
func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func routeID(r *http.Request, part int) (int64, bool) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/task/"), "/"), "/")
	if len(parts) <= part {
		return 0, false
	}
	id, err := strconv.ParseInt(parts[part], 10, 64)
	return id, err == nil && id > 0
}
func taskOut(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
