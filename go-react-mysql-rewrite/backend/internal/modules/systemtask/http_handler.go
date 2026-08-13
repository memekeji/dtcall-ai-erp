package systemtask

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct {
	store Store
	auth  Authorizer
}
type Option func(*Handler)

func WithAuthorizer(auth Authorizer) Option { return func(h *Handler) { h.auth = auth } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}

func (h Handler) Register(mux *http.ServeMux) {
	h.reg(mux, "GET /system/task/{$}", "system.view_systemtask", h.list)
	h.reg(mux, "POST /system/task/add/", "system.add_systemtask", h.save)
	h.reg(mux, "GET /system/task/{id}/", "system.view_systemtask", h.detail)
	h.reg(mux, "GET /system/task/{id}/runs/", "system.view_systemtask", h.runs)
	mux.HandleFunc("POST /system/task/{rest...}", h.action)
}
func (h Handler) reg(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.auth != nil {
		handler = h.auth.Require(permission, next)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) authorized(permission string, next http.HandlerFunc) http.Handler {
	if h.auth != nil {
		return h.auth.Require(permission, next)
	}
	return next
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) != 2 {
		http.NotFound(w, r)
		return
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	if err != nil || id < 1 {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", parts[0])
	switch parts[1] {
	case "edit":
		h.authorized("system.change_systemtask", h.save).ServeHTTP(w, r)
	case "toggle":
		h.authorized("system.change_systemtask", h.toggle).ServeHTTP(w, r)
	case "trigger":
		h.authorized("system.change_systemtask", h.trigger).ServeHTTP(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	page, _ := strconv.Atoi(r.URL.Query().Get("page"))
	if page < 1 {
		page = 1
	}
	size, _ := strconv.Atoi(r.URL.Query().Get("page_size"))
	if size < 1 || size > 100 {
		size = 20
	}
	result, err := h.store.List(r.Context(), Query{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: r.URL.Query().Get("status"), Page: page, PageSize: size})
	if err != nil {
		write(w, 500, map[string]any{"code": 1, "msg": "获取定时任务失败"})
		return
	}
	write(w, 200, map[string]any{"code": 0, "data": result})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	task, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	write(w, 200, map[string]any{"code": 0, "data": task})
}
func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	task := Task{ID: requestID(r), Name: strings.TrimSpace(r.FormValue("name")), Command: strings.TrimSpace(r.FormValue("command")), CronExpression: strings.TrimSpace(r.FormValue("cron_expression")), Description: strings.TrimSpace(r.FormValue("description")), Status: r.FormValue("status")}
	if task.Name == "" || task.Command == "" || task.CronExpression == "" {
		write(w, 400, map[string]any{"code": 1, "msg": "任务名称、命令和Cron表达式不能为空"})
		return
	}
	if task.Status == "" {
		task.Status = "inactive"
	}
	if task.Status != "active" && task.Status != "inactive" {
		write(w, 400, map[string]any{"code": 1, "msg": "任务状态无效"})
		return
	}
	if task.ID > 0 {
		previous, err := h.store.Get(r.Context(), task.ID)
		if err != nil {
			notFound(w)
			return
		}
		task.RunCount, task.ErrorCount, task.LastError, task.LastRunTime, task.NextRunTime, task.CreatorID = previous.RunCount, previous.ErrorCount, previous.LastError, previous.LastRunTime, previous.NextRunTime, previous.CreatorID
	}
	saved, err := h.store.Save(r.Context(), task)
	if err != nil {
		write(w, 500, map[string]any{"code": 1, "msg": "保存定时任务失败"})
		return
	}
	write(w, 200, map[string]any{"code": 0, "msg": "定时任务保存成功", "data": saved})
}
func (h Handler) toggle(w http.ResponseWriter, r *http.Request) {
	task, err := h.store.Toggle(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	message := "任务已启用"
	if task.Status == "inactive" {
		message = "任务已禁用"
	}
	write(w, 200, map[string]any{"success": true, "message": message, "status": task.Status, "data": task})
}
func (h Handler) trigger(w http.ResponseWriter, r *http.Request) {
	run, err := h.store.Trigger(r.Context(), requestID(r), time.Now())
	if err != nil {
		notFound(w)
		return
	}
	write(w, 200, map[string]any{"code": 0, "msg": "任务已加入受管执行队列", "data": run})
}
func (h Handler) runs(w http.ResponseWriter, r *http.Request) {
	runs, err := h.store.ListRuns(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	write(w, 200, map[string]any{"code": 0, "data": runs})
}
func requestID(r *http.Request) int64 {
	id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id
}
func notFound(w http.ResponseWriter) {
	write(w, 404, map[string]any{"code": 1, "msg": "定时任务不存在"})
}
func write(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}
