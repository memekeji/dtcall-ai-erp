package productiontask

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /production/task/execution/", "production.view_productiontask", h.read)
	mux.HandleFunc("POST /production/task/execution/", h.mutate)
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) { var handler http.Handler = next; if h.authorizer != nil { handler = h.authorizer.Require(permission, handler) }; mux.Handle(pattern, handler) }
func (h Handler) user(r *http.Request) (int64, bool) { if h.currentUser == nil { return 0, false }; return h.currentUser(r) }
func (h Handler) read(w http.ResponseWriter, r *http.Request) {
	if strings.Trim(strings.TrimPrefix(r.URL.Path, "/production/task/execution/"), "/") != "datalist" { out(w, map[string]any{"code": 1, "msg": "生产任务不存在"}); return }
	if _, ok := h.user(r); !ok { out(w, map[string]any{"code": 401, "msg": "登录已过期"}); return }
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: intQuery(r, "status"), AssigneeID: idQuery(r, "assignee"), EquipmentID: idQuery(r, "equipment"), Page: positiveQuery(r, "page", 1), Limit: positiveQuery(r, "limit", 20)}
	items, count, err := h.store.List(r.Context(), filter)
	if err != nil { out(w, map[string]any{"code": 1, "msg": "获取生产任务失败", "count": 0, "data": []Task{}}); return }
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/production/task/execution/"), "/"), "/")
	var next http.HandlerFunc; permission := ""
	switch {
	case len(parts) == 1 && parts[0] == "add": next, permission = h.create, "production.add_productiontask"
	case len(parts) == 2 && parts[0] == "edit": next, permission = h.update, "production.change_productiontask"
	case len(parts) == 2 && parts[0] == "delete": next, permission = h.delete, "production.delete_productiontask"
	case len(parts) == 2 && (parts[0] == "start" || parts[0] == "complete" || parts[0] == "suspend" || parts[0] == "resume"): action := parts[0]; next, permission = func(w http.ResponseWriter, r *http.Request) { h.transition(w, r, action) }, "production.change_productiontask"
	default: http.NotFound(w, r); return
	}
	var handler http.Handler = next; if h.authorizer != nil { handler = h.authorizer.Require(permission, handler) }; handler.ServeHTTP(w, r)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) { userID, ok := h.user(r); input, message := input(r); if !ok { out(w, map[string]any{"code": 401, "msg": "登录已过期"}); return }; if message != "" { out(w, map[string]any{"code": 1, "msg": message}); return }; item, err := h.store.Create(r.Context(), userID, input); if err != nil { out(w, map[string]any{"code": 1, "msg": "生产任务创建失败"}); return }; out(w, map[string]any{"code": 0, "msg": "生产任务创建成功", "data": map[string]any{"id": item.ID}}) }
func (h Handler) update(w http.ResponseWriter, r *http.Request) { userID, ok := h.user(r); id, validID := routeID(r); input, message := input(r); if !ok || !validID || message != "" { out(w, map[string]any{"code": 1, "msg": "生产任务参数错误"}); return }; if h.store.Update(r.Context(), userID, id, input) != nil { out(w, map[string]any{"code": 1, "msg": "生产任务更新失败"}); return }; out(w, map[string]any{"code": 0, "msg": "生产任务更新成功"}) }
func (h Handler) delete(w http.ResponseWriter, r *http.Request) { userID, ok := h.user(r); id, validID := routeID(r); if !ok || !validID || h.store.Delete(r.Context(), userID, id) != nil { out(w, map[string]any{"code": 1, "msg": "生产任务删除失败"}); return }; out(w, map[string]any{"code": 0, "msg": "生产任务删除成功"}) }
func (h Handler) transition(w http.ResponseWriter, r *http.Request, action string) { userID, ok := h.user(r); id, validID := routeID(r); _ = r.ParseForm(); reason := strings.TrimSpace(r.FormValue("reason")); if !ok || !validID || (action == "suspend" && reason == "") { out(w, map[string]any{"code": 1, "msg": "生产任务参数错误"}); return }; if h.store.Transition(r.Context(), userID, id, action, reason) != nil { out(w, map[string]any{"code": 1, "msg": "当前状态不可执行该操作"}); return }; out(w, map[string]any{"code": 0, "msg": transitionMessage(action)}) }
func input(r *http.Request) (Input, string) { _ = r.ParseForm(); v := Input{PlanID: formID(r, "plan_id"), Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), ProcedureID: formID(r, "procedure_id"), EquipmentID: formID(r, "equipment_id"), Quantity: decimal(r.FormValue("quantity")), PlanStartTime: dateTime(r.FormValue("plan_start_time")), PlanEndTime: dateTime(r.FormValue("plan_end_time")), Status: formInt(r, "status"), AssigneeID: formID(r, "assignee_id"), Description: strings.TrimSpace(r.FormValue("description"))}; if v.PlanID < 1 || v.Name == "" || v.Code == "" || v.ProcedureID < 1 || v.Quantity == "" || v.PlanStartTime == "" || v.PlanEndTime == "" || v.PlanEndTime < v.PlanStartTime || v.Status < 1 || v.Status > 6 { return Input{}, "请填写所有必填字段" }; return v, "" }
func decimal(value string) string { parsed, err := strconv.ParseFloat(value, 64); if err != nil || parsed <= 0 { return "" }; return value }
func dateTime(value string) string { parsed, err := time.Parse("2006-01-02T15:04", value); if err != nil { return "" }; return parsed.Format("2006-01-02 15:04:05") }
func transitionMessage(action string) string { return map[string]string{"start": "任务已开始", "complete": "任务已完成", "suspend": "任务已挂起", "resume": "任务已恢复"}[action] }
func formID(r *http.Request, name string) int64 { value, _ := strconv.ParseInt(r.FormValue(name), 10, 64); return value }
func formInt(r *http.Request, name string) int { value, _ := strconv.Atoi(r.FormValue(name)); return value }
func intQuery(r *http.Request, name string) int { value, _ := strconv.Atoi(r.URL.Query().Get(name)); return value }
func idQuery(r *http.Request, name string) int64 { value, _ := strconv.ParseInt(r.URL.Query().Get(name), 10, 64); return value }
func positiveQuery(r *http.Request, name string, fallback int) int { value := intQuery(r, name); if value < 1 { return fallback }; return value }
func routeID(r *http.Request) (int64, bool) { parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/production/task/execution/"), "/"), "/"); if len(parts) != 2 { return 0, false }; value, err := strconv.ParseInt(parts[1], 10, 64); return value, err == nil && value > 0 }
func out(w http.ResponseWriter, value any) { w.Header().Set("Content-Type", "application/json; charset=utf-8"); _ = json.NewEncoder(w).Encode(value) }
