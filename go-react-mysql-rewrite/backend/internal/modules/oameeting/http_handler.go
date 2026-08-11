package oameeting

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /oa/meeting/datalist/", h.list)
	mux.HandleFunc("GET /oa/meeting/list/", h.list)
	mux.HandleFunc("GET /oa/meeting/view/{id}/", h.detail)
	mux.HandleFunc("GET /oa/meeting/get_info/{id}/", h.detail)
	mux.HandleFunc("POST /oa/meeting/apply/", h.create)
	mux.HandleFunc("POST /oa/meeting/delete/", h.delete)
	mux.HandleFunc("POST /oa/meeting/update_summary/", h.updateSummary)
	mux.HandleFunc("GET /oa/meeting/minutes/", h.minutes)
	mux.HandleFunc("GET /oa/meeting/rooms/", h.rooms)
	mux.HandleFunc("GET /oa/user/all/", h.users)
}

func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("keywords")), HostID: strings.TrimSpace(r.URL.Query().Get("host_id"))}
	if filter.Search == "" {
		filter.Search = strings.TrimSpace(r.URL.Query().Get("search"))
	}
	filter.DateFrom, filter.DateTo = dateRange(r.URL.Query().Get("diff_time"))
	items, count, err := h.store.List(r.Context(), userID, filter)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议记录加载失败", "count": 0, "data": []Meeting{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, valid := pathID(r)
	if !ok {
		unauthorized(w)
		return
	}
	if !valid {
		output(w, map[string]any{"code": 1, "msg": "会议不存在"})
		return
	}
	item, err := h.store.Detail(r.Context(), userID, id)
	if errors.Is(err, ErrForbidden) {
		output(w, map[string]any{"code": 403, "msg": "无权限查看此会议"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议不存在"})
		return
	}
	output(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	input, message := meetingInput(r)
	if message != "" {
		output(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), userID, input)
	if errors.Is(err, ErrRoomConflict) {
		output(w, map[string]any{"code": 1, "msg": "会议室该时段已被占用"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议创建失败"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "会议预订成功", "data": map[string]any{"id": item.ID, "reservation_id": item.ID}})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	_ = r.ParseForm()
	id, err := strconv.ParseInt(r.FormValue("id"), 10, 64)
	if err != nil || id < 1 || h.store.Delete(r.Context(), userID, id) != nil {
		output(w, map[string]any{"code": 1, "msg": "会议记录不存在或无权限删除"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func (h Handler) updateSummary(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	var body struct {
		MeetingID  int64  `json:"meeting_id"`
		Summary    string `json:"summary"`
		Resolution string `json:"resolution"`
	}
	if json.NewDecoder(r.Body).Decode(&body) != nil || body.MeetingID < 1 {
		output(w, map[string]any{"code": 1, "msg": "会议ID不能为空"})
		return
	}
	if err := h.store.UpdateSummary(r.Context(), userID, body.MeetingID, strings.TrimSpace(body.Summary), strings.TrimSpace(body.Resolution)); err != nil {
		output(w, map[string]any{"code": 1, "msg": "无权限编辑此会议纪要"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "会议纪要更新成功"})
}
func (h Handler) minutes(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	id, err := strconv.ParseInt(r.URL.Query().Get("id"), 10, 64)
	if err != nil || id < 1 {
		output(w, map[string]any{"code": 1, "msg": "会议ID不能为空"})
		return
	}
	item, err := h.store.Detail(r.Context(), userID, id)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "未找到对应的会议记录"})
		return
	}
	output(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) rooms(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthorized(w)
		return
	}
	items, err := h.store.Rooms(r.Context())
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "会议室加载失败", "data": []Room{}})
		return
	}
	output(w, map[string]any{"code": 0, "data": items})
}
func (h Handler) users(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthorized(w)
		return
	}
	items, err := h.store.Users(r.Context())
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "用户加载失败", "data": []User{}})
		return
	}
	output(w, map[string]any{"code": 0, "data": items})
}
func meetingInput(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	start, startErr := parseTime(r.FormValue("meeting_date"))
	end, endErr := parseTime(r.FormValue("end_time"))
	input := Input{Title: strings.TrimSpace(r.FormValue("title")), MeetingType: strings.TrimSpace(r.FormValue("meeting_type")), Content: strings.TrimSpace(r.FormValue("content")), Location: strings.TrimSpace(r.FormValue("location")), MeetingDate: start, EndTime: end}
	input.RoomID, _ = strconv.ParseInt(r.FormValue("room_id"), 10, 64)
	if input.MeetingType == "" {
		input.MeetingType = "regular"
	}
	for _, raw := range strings.Split(r.FormValue("join_uids"), ",") {
		if id, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64); err == nil && id > 0 {
			input.ParticipantIDs = append(input.ParticipantIDs, id)
		}
	}
	if input.Title == "" || startErr != nil || endErr != nil {
		return Input{}, "请填写所有必填字段"
	}
	if !input.EndTime.After(input.MeetingDate) {
		return Input{}, "会议结束时间必须晚于开始时间"
	}
	return input, ""
}
func parseTime(value string) (time.Time, error) {
	for _, layout := range []string{"2006-01-02 15:04:05", "2006-01-02T15:04", time.RFC3339} {
		if parsed, err := time.ParseInLocation(layout, strings.TrimSpace(value), time.Local); err == nil {
			return parsed, nil
		}
	}
	return time.Time{}, errors.New("invalid time")
}
func dateRange(value string) (string, string) {
	parts := strings.Split(value, "~")
	if len(parts) != 2 {
		return "", ""
	}
	return strings.TrimSpace(parts[0]), strings.TrimSpace(parts[1])
}
func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func unauthorized(w http.ResponseWriter) {
	output(w, map[string]any{"code": 401, "msg": "登录已过期"})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
