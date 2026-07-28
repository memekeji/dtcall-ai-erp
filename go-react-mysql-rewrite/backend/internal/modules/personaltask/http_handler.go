package personaltask

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	var list http.Handler = http.HandlerFunc(h.list)
	if h.authorizer != nil {
		list = h.authorizer.Require("personal.view_personaltask", list)
	}
	mux.Handle("GET /personal/task/", list)
	mux.HandleFunc("POST /personal/task/", h.route)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		out(w, map[string]any{"code": 401})
		return
	}
	priority, _ := strconv.Atoi(r.URL.Query().Get("priority"))
	items, count, err := h.store.List(r.Context(), u, Filter{Status: r.URL.Query().Get("status"), Priority: priority})
	if err != nil {
		out(w, map[string]any{"code": 1, "data": []Task{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": count, "data": items})
}
func (h Handler) route(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/task/"), "/"), "/")
	var next http.HandlerFunc
	var permission string
	if len(parts) == 1 && parts[0] == "add" {
		next, permission = h.create, "personal.add_personaltask"
	}
	if len(parts) == 2 {
		if parts[1] == "toggle" {
			next, permission = h.toggle, "personal.change_personaltask"
		}
		if parts[1] == "edit" {
			next, permission = h.update, "personal.change_personaltask"
		}
		if parts[1] == "delete" {
			next, permission = h.remove, "personal.delete_personaltask"
		}
	}
	if next == nil {
		out(w, map[string]any{"code": 1, "msg": "任务不存在"})
		return
	}
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, handler)
	}
	handler.ServeHTTP(w, r)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		out(w, map[string]any{"code": 401})
		return
	}
	input, msg := input(r)
	if msg != "" {
		out(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	item, err := h.store.Create(r.Context(), u, input)
	if err != nil {
		out(w, map[string]any{"code": 1})
		return
	}
	out(w, map[string]any{"code": 0, "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	id, okID := id(r)
	input, msg := input(r)
	if !ok || !okID || msg != "" {
		out(w, map[string]any{"code": 1, "msg": "任务参数错误"})
		return
	}
	if h.store.Update(r.Context(), u, id, input) != nil {
		out(w, map[string]any{"code": 1})
		return
	}
	out(w, map[string]any{"code": 0})
}
func (h Handler) remove(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	id, okID := id(r)
	if !ok || !okID || h.store.Delete(r.Context(), u, id) != nil {
		out(w, map[string]any{"code": 1})
		return
	}
	out(w, map[string]any{"code": 0})
}
func (h Handler) toggle(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	id, okID := id(r)
	if !ok || !okID {
		out(w, map[string]any{"code": 1})
		return
	}
	item, err := h.store.Toggle(r.Context(), u, id)
	if err != nil {
		out(w, map[string]any{"code": 1})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func input(r *http.Request) (Input, string) {
	p, _ := strconv.Atoi(r.FormValue("priority"))
	g, _ := strconv.Atoi(r.FormValue("progress"))
	dueDate, validDueDate := optionalDateTime(r.FormValue("due_date"))
	estimatedHours, validEstimatedHours := optionalFloat(r.FormValue("estimated_hours"))
	actualHours, validActualHours := optionalFloat(r.FormValue("actual_hours"))
	v := Input{Title: strings.TrimSpace(r.FormValue("title")), Description: strings.TrimSpace(r.FormValue("description")), Status: r.FormValue("status"), Priority: p, Progress: g, DueDate: dueDate, EstimatedHours: estimatedHours, ActualHours: actualHours}
	if v.Title == "" || v.Priority < 1 || v.Priority > 4 || !map[string]bool{"todo": true, "in_progress": true, "completed": true, "cancelled": true}[v.Status] || v.Progress < 0 || v.Progress > 100 || !validDueDate || !validEstimatedHours || !validActualHours {
		return Input{}, "任务参数错误"
	}
	return v, ""
}
func optionalDateTime(value string) (string, bool) {
	if value == "" {
		return "", true
	}
	parsed, err := time.Parse("2006-01-02T15:04", value)
	if err != nil {
		return "", false
	}
	return parsed.Format("2006-01-02 15:04:05"), true
}
func optionalFloat(value string) (*float64, bool) {
	if value == "" {
		return nil, true
	}
	parsed, err := strconv.ParseFloat(value, 64)
	if err != nil || parsed < 0 {
		return nil, false
	}
	return &parsed, true
}
func id(r *http.Request) (int64, bool) {
	p := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/task/"), "/"), "/")
	if len(p) != 2 {
		return 0, false
	}
	v, e := strconv.ParseInt(p[0], 10, 64)
	return v, e == nil && v > 0
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
