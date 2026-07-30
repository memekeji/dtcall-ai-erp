package productiondayplan

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

const basePath = "/production/line/dayplan/"

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET "+basePath, "production.view_productionlinedayplan", h.read)
	mux.HandleFunc("POST "+basePath, h.mutate)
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
	if strings.Trim(strings.TrimPrefix(r.URL.Path, basePath), "/") != "datalist" {
		http.NotFound(w, r)
		return
	}
	if _, ok := h.user(r); !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: intQuery(r, "status"), ProductionPlanID: idQuery(r, "production_plan_id"), Page: positiveQuery(r, "page", 1), Limit: positiveQuery(r, "limit", 20)}
	items, count, err := h.store.List(r.Context(), filter)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取生产线日计划失败", "count": 0, "data": []DayPlan{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, basePath), "/"), "/")
	var next http.HandlerFunc
	permission := ""
	switch {
	case len(parts) == 1 && parts[0] == "add":
		next, permission = h.create, "production.add_productionlinedayplan"
	case len(parts) == 2 && parts[0] == "edit":
		next, permission = h.update, "production.change_productionlinedayplan"
	case len(parts) == 2 && parts[0] == "delete":
		next, permission = h.delete, "production.delete_productionlinedayplan"
	case len(parts) == 2 && validAction(parts[0]):
		action := parts[0]
		next, permission = func(w http.ResponseWriter, r *http.Request) { h.transition(w, r, action) }, "production.change_productionlinedayplan"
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
		out(w, map[string]any{"code": 1, "msg": "生产线日计划创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "生产线日计划创建成功", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := routeID(r)
	input, message := input(r)
	if !ok || !validID || message != "" {
		out(w, map[string]any{"code": 1, "msg": "请填写所有必填字段"})
		return
	}
	if h.store.Update(r.Context(), userID, id, input) != nil {
		out(w, map[string]any{"code": 1, "msg": "生产线日计划更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "生产线日计划更新成功"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := routeID(r)
	if !ok || !validID || h.store.Delete(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "生产线日计划删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "生产线日计划删除成功"})
}
func (h Handler) transition(w http.ResponseWriter, r *http.Request, action string) {
	userID, ok := h.user(r)
	id, validID := routeID(r)
	if !ok || !validID || h.store.Transition(r.Context(), userID, id, action) != nil {
		out(w, map[string]any{"code": 1, "msg": "当前状态不可执行该操作"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": transitionMessage(action)})
}
func input(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	v := Input{Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), ProductionLine: strings.TrimSpace(r.FormValue("production_line")), PlanDate: date(r.FormValue("plan_date")), ProductionPlanID: formID(r, "production_plan_id"), Quantity: decimal(r.FormValue("quantity")), CompletedQuantity: nonNegativeDecimal(r.FormValue("completed_quantity")), Status: formInt(r, "status"), ManagerID: formID(r, "manager_id"), Description: strings.TrimSpace(r.FormValue("description"))}
	if v.Name == "" || v.Code == "" || v.ProductionLine == "" || v.PlanDate == "" || v.ProductionPlanID < 1 || v.Quantity == "" || v.CompletedQuantity == "" || v.Status < 1 || v.Status > 5 {
		return Input{}, "请填写所有必填字段"
	}
	return v, ""
}
func validAction(action string) bool {
	return action == "review" || action == "start" || action == "complete" || action == "cancel"
}
func transitionMessage(action string) string {
	return map[string]string{"review": "日计划已审核", "start": "日计划已启动", "complete": "日计划已完成", "cancel": "日计划已取消"}[action]
}
func decimal(value string) string {
	parsed, err := strconv.ParseFloat(value, 64)
	if err != nil || parsed <= 0 {
		return ""
	}
	return value
}
func nonNegativeDecimal(value string) string {
	if value == "" {
		return "0"
	}
	parsed, err := strconv.ParseFloat(value, 64)
	if err != nil || parsed < 0 {
		return ""
	}
	return value
}
func date(value string) string {
	parsed, err := time.Parse("2006-01-02", value)
	if err != nil {
		return ""
	}
	return parsed.Format("2006-01-02")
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
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, basePath), "/"), "/")
	if len(parts) != 2 {
		return 0, false
	}
	value, err := strconv.ParseInt(parts[1], 10, 64)
	return value, err == nil && value > 0
}
func out(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
