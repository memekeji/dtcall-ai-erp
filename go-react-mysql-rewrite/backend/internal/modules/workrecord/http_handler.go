package workrecord

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /personal/record/", "personal.view_workrecord", h.list)
	h.handle(mux, "GET /personal/workcalendar/", "personal.view_workrecord", h.calendar)
	mux.HandleFunc("POST /personal/record/", h.mutateRoute)
}
func (h Handler) calendar(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	year, yearErr := strconv.Atoi(request.URL.Query().Get("year"))
	month, monthErr := strconv.Atoi(request.URL.Query().Get("month"))
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if yearErr != nil || monthErr != nil || month < 1 || month > 12 {
		writeJSON(writer, map[string]any{"code": 1, "msg": "年月参数错误"})
		return
	}
	start := time.Date(year, time.Month(month), 1, 0, 0, 0, 0, time.Local)
	end := start.AddDate(0, 1, -1)
	items, count, err := h.store.List(request.Context(), userID, Filter{DateFrom: start.Format("2006-01-02"), DateTo: end.Format("2006-01-02")})
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "工作日历加载失败", "data": []Record{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "count": count, "data": items})
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	mux.Handle(pattern, wrapped)
}
func (h Handler) user(request *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(request)
}
func (h Handler) list(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	f := Filter{Search: strings.TrimSpace(request.URL.Query().Get("search")), WorkType: strings.TrimSpace(request.URL.Query().Get("work_type")), DateFrom: request.URL.Query().Get("date_from"), DateTo: request.URL.Query().Get("date_to")}
	items, count, err := h.store.List(request.Context(), userID, f)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "工作记录加载失败", "count": 0, "data": []Record{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) mutateRoute(writer http.ResponseWriter, request *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(request.URL.Path, "/personal/record/"), "/"), "/")
	var next http.HandlerFunc
	var permission string
	if len(parts) == 1 && parts[0] == "add" {
		next, permission = h.create, "personal.add_workrecord"
	}
	if len(parts) == 2 && parts[1] == "edit" {
		next, permission = h.update, "personal.change_workrecord"
	}
	if len(parts) == 2 && parts[1] == "delete" {
		next, permission = h.delete, "personal.delete_workrecord"
	}
	if next == nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "工作记录不存在"})
		return
	}
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	wrapped.ServeHTTP(writer, request)
}
func (h Handler) create(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	input, message := parseInput(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if message != "" {
		writeJSON(writer, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(request.Context(), userID, input)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "工作记录保存成功！", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	id, idOK := recordID(request)
	input, message := parseInput(request)
	if !ok || !idOK || message != "" {
		writeJSON(writer, map[string]any{"code": 1, "msg": "工作记录参数错误"})
		return
	}
	if err := h.store.Update(request.Context(), userID, id, input); err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "工作记录不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "工作记录保存成功！"})
}
func (h Handler) delete(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	id, idOK := recordID(request)
	if !ok || !idOK || h.store.Delete(request.Context(), userID, id) != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "工作记录不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "工作记录删除成功！"})
}
func parseInput(request *http.Request) (Input, string) {
	duration, durationErr := strconv.ParseFloat(request.FormValue("duration"), 64)
	progress, progressErr := strconv.Atoi(request.FormValue("progress"))
	difficulty, difficultyErr := strconv.Atoi(request.FormValue("difficulty"))
	input := Input{Title: strings.TrimSpace(request.FormValue("title")), Content: strings.TrimSpace(request.FormValue("content")), WorkType: request.FormValue("work_type"), WorkDate: request.FormValue("work_date"), StartTime: request.FormValue("start_time"), EndTime: request.FormValue("end_time"), Duration: duration, Progress: progress, Difficulty: difficulty, Result: strings.TrimSpace(request.FormValue("result")), Problem: strings.TrimSpace(request.FormValue("problem")), NextPlan: strings.TrimSpace(request.FormValue("next_plan"))}
	if input.Title == "" || input.Content == "" || durationErr != nil || input.Duration < 0 || progressErr != nil || input.Progress < 0 || input.Progress > 100 || difficultyErr != nil || input.Difficulty < 1 || input.Difficulty > 5 || !workTypes[input.WorkType] || !validDate(input.WorkDate) || !validTime(input.StartTime) || !validTime(input.EndTime) {
		return Input{}, "工作记录参数错误"
	}
	return input, ""
}

var workTypes = map[string]bool{"daily": true, "project": true, "meeting": true, "training": true, "other": true}

func validDate(value string) bool { _, err := time.Parse("2006-01-02", value); return err == nil }
func validTime(value string) bool { _, err := time.Parse("15:04", value); return err == nil }
func recordID(request *http.Request) (int64, bool) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(request.URL.Path, "/personal/record/"), "/"), "/")
	if len(parts) != 2 {
		return 0, false
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	return id, err == nil && id > 0
}
func writeJSON(writer http.ResponseWriter, value any) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(writer).Encode(value)
}
