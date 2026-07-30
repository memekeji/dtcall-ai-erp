package meetingminutes

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /personal/minutes/", "personal.view_meetingminutes", h.readRoute)
	mux.HandleFunc("POST /personal/minutes/", h.mutateRoute)
}
func (h Handler) readRoute(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/minutes/"), "/"), "/")
	if len(parts) == 1 && parts[0] == "" {
		h.list(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "download" {
		h.downloadID(w, r, parts[1])
		return
	}
	if len(parts) == 3 && parts[0] == "preview" && parts[1] == "config" {
		h.previewConfig(w, r, parts[2])
		return
	}
	if len(parts) == 3 && parts[0] == "preview" && parts[1] == "document" {
		h.previewDocument(w, r, parts[2])
		return
	}
	if len(parts) == 2 && parts[0] == "preview" {
		h.previewPage(w, r, parts[1])
		return
	}
	if len(parts) == 2 && parts[1] == "view" {
		h.detailID(w, r, parts[0])
		return
	}
	out(w, map[string]any{"code": 1, "msg": "会议纪要不存在"})
}
func (h Handler) download(w http.ResponseWriter, r *http.Request) {
	h.downloadID(w, r, r.PathValue("id"))
}
func (h Handler) downloadID(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	id, err := strconv.ParseInt(rawID, 10, 64)
	if !ok || err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "会议纪要不存在"})
		return
	}
	item, err := h.store.Detail(r.Context(), user, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "您没有权限访问此会议纪要"})
		return
	}
	document, err := buildDOCX(item)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "会议纪要文档生成失败"})
		return
	}
	w.Header().Set("Content-Type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
	w.Header().Set("Content-Disposition", `attachment; filename="meeting-minutes.docx"`)
	_, _ = w.Write(document)
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	mux.Handle(pattern, wrapped)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	items, count, err := h.store.List(r.Context(), user, Filter{Search: strings.TrimSpace(r.URL.Query().Get("search")), MeetingType: r.URL.Query().Get("meeting_type"), DateFrom: r.URL.Query().Get("date_from"), DateTo: r.URL.Query().Get("date_to")})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "会议纪要加载失败", "count": 0, "data": []Minute{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	h.detailID(w, r, r.PathValue("id"))
}
func (h Handler) detailID(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	id, err := strconv.ParseInt(rawID, 10, 64)
	if !ok || err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "会议纪要不存在"})
		return
	}
	item, err := h.store.Detail(r.Context(), user, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "您没有权限查看此会议纪要"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) mutateRoute(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/minutes/"), "/"), "/")
	var next http.HandlerFunc
	permission := ""
	if len(parts) == 1 && parts[0] == "add" {
		next, permission = h.create, "personal.add_meetingminutes"
	}
	if len(parts) == 2 && parts[1] == "edit" {
		next, permission = h.update, "personal.change_meetingminutes"
	}
	if len(parts) == 2 && parts[1] == "delete" {
		next, permission = h.delete, "personal.delete_meetingminutes"
	}
	if next == nil {
		out(w, map[string]any{"code": 1, "msg": "会议纪要不存在"})
		return
	}
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	wrapped.ServeHTTP(w, r)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	input, msg := parse(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if msg != "" {
		out(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	item, err := h.store.Create(r.Context(), user, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "会议纪要保存成功！", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	id, idOK := minuteID(r)
	input, msg := parse(r)
	if !ok || !idOK || msg != "" {
		out(w, map[string]any{"code": 1, "msg": "会议纪要参数错误"})
		return
	}
	if h.store.Update(r.Context(), user, id, input) != nil {
		out(w, map[string]any{"code": 1, "msg": "您没有权限编辑此会议纪要"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "会议纪要保存成功！"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	id, idOK := minuteID(r)
	if !ok || !idOK || h.store.Delete(r.Context(), user, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "您没有权限删除此会议纪要"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "会议纪要删除成功！"})
}
func parse(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	input := Input{Title: strings.TrimSpace(r.FormValue("title")), MeetingType: r.FormValue("meeting_type"), MeetingDate: r.FormValue("meeting_date"), Location: strings.TrimSpace(r.FormValue("location")), Host: strings.TrimSpace(r.FormValue("host")), Attendees: strings.TrimSpace(r.FormValue("attendees")), Content: strings.TrimSpace(r.FormValue("content")), Decisions: strings.TrimSpace(r.FormValue("decisions")), ActionItems: strings.TrimSpace(r.FormValue("action_items")), Attachments: strings.TrimSpace(r.FormValue("attachments")), Public: r.FormValue("is_public") == "true" || r.FormValue("is_public") == "1" || r.FormValue("is_public") == "on"}
	input.MeetingRecord, _ = strconv.ParseInt(r.FormValue("meeting_id"), 10, 64)
	valid := map[string]bool{"regular": true, "project": true, "training": true, "review": true, "emergency": true, "other": true}
	meetingTime, err := time.Parse("2006-01-02T15:04", input.MeetingDate)
	if input.Title == "" || err != nil || !valid[input.MeetingType] {
		return Input{}, "会议纪要参数错误"
	}
	if meetingTime.After(time.Now()) {
		return Input{}, "会议时间不能是未来时间"
	}
	return input, ""
}
func minuteID(r *http.Request) (int64, bool) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/minutes/"), "/"), "/")
	if len(parts) != 2 {
		return 0, false
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	return id, err == nil && id > 0
}
func out(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
