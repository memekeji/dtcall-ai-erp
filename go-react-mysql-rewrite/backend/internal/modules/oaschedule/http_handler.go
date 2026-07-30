package oaschedule

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /oa/schedule/", h.read)
	mux.HandleFunc("POST /oa/schedule/", h.mutate)
}
func (h Handler) read(w http.ResponseWriter, r *http.Request) {
	part := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/oa/schedule/"), "/"), "/")
	switch {
	case len(part) == 1 && part[0] == "":
		h.list(w, r)
	case len(part) == 1 && part[0] == "calendar":
		h.calendar(w, r)
	case len(part) == 2 && part[0] == "view":
		h.detail(w, r, part[1])
	default:
		out(w, map[string]any{"code": 1, "msg": "日程不存在"})
	}
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	part := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/oa/schedule/"), "/"), "/")
	switch {
	case len(part) == 1 && part[0] == "add":
		h.create(w, r)
	case len(part) == 2 && part[0] == "delete":
		h.delete(w, r, part[1])
	default:
		out(w, map[string]any{"code": 1, "msg": "日程不存在"})
	}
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
		unauthenticated(w)
		return
	}
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("keywords")), DateFrom: r.URL.Query().Get("date_from"), DateTo: r.URL.Query().Get("date_to")}
	filter.LaborType, _ = strconv.Atoi(r.URL.Query().Get("labor_type"))
	items, count, err := h.store.List(r.Context(), user, filter)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "日程数据加载失败", "data": []Schedule{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) calendar(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	filter := Filter{DateFrom: r.URL.Query().Get("start"), DateTo: r.URL.Query().Get("end")}
	if !validDate(filter.DateFrom) || !validDate(filter.DateTo) || filter.DateFrom > filter.DateTo {
		out(w, map[string]any{"code": 1, "msg": "日期范围错误"})
		return
	}
	items, _, err := h.store.List(r.Context(), user, filter)
	if err != nil {
		out(w, []CalendarEvent{})
		return
	}
	events, daily := make([]CalendarEvent, 0, len(items)), map[string]float64{}
	for _, item := range items {
		events = append(events, CalendarEvent{ID: item.ID, Title: "[" + trimFloat(item.LaborTime) + "工时] " + item.Title, Start: item.StartTime, End: item.EndTime, BackgroundColor: "#12bb37", BorderColor: "#12bb37"})
		daily[item.StartTime[:10]] += item.LaborTime
	}
	for day, hours := range daily {
		events = append(events, CalendarEvent{Title: "【当天总工时：" + trimFloat(hours) + "】", Start: day, End: day, BackgroundColor: "#eeeeee", BorderColor: "#eeeeee"})
	}
	out(w, events)
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	id, err := strconv.ParseInt(rawID, 10, 64)
	if !ok || err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "日程不存在"})
		return
	}
	item, err := h.store.Detail(r.Context(), user, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限查看此日程"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": item})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	input, message := parseInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	now := h.clock()
	if input.StartTime.After(now) {
		out(w, map[string]any{"code": 1, "msg": "开始时间不能大于现在时间"})
		return
	}
	if !input.EndTime.After(input.StartTime) {
		out(w, map[string]any{"code": 1, "msg": "结束时间需要大于开始时间"})
		return
	}
	if input.StartTime.Format("2006-01-02") != input.EndTime.Format("2006-01-02") {
		out(w, map[string]any{"code": 1, "msg": "结束时间与开始时间必须是同一天"})
		return
	}
	item, err := h.store.Create(r.Context(), user, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "您所选的时间区间已有工作记录，请重新选时间"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "操作成功", "data": map[string]any{"id": item.ID, "aid": item.ID}})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	id, err := strconv.ParseInt(rawID, 10, 64)
	if !ok || err != nil || id < 1 || h.store.Delete(r.Context(), user, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "仅创建人可删除该日程"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func parseInput(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	start, startErr := parseTime(r.FormValue("start_time"))
	end, endErr := parseTime(r.FormValue("end_time"))
	laborType, typeErr := strconv.Atoi(r.FormValue("labor_type"))
	if laborType == 0 {
		laborType = 1
	}
	category, _ := strconv.ParseInt(r.FormValue("cid"), 10, 64)
	task, _ := strconv.ParseInt(r.FormValue("tid"), 10, 64)
	input := Input{Title: strings.TrimSpace(r.FormValue("title")), Content: strings.TrimSpace(r.FormValue("content")), StartTime: start, EndTime: end, LaborType: laborType, CategoryID: category, TaskID: task}
	if input.Title == "" || startErr != nil || endErr != nil || typeErr != nil || (input.LaborType != 1 && input.LaborType != 2) {
		return Input{}, "日程参数错误"
	}
	return input, ""
}
func parseTime(value string) (time.Time, error) {
	for _, layout := range []string{"2006-01-02T15:04", "2006-01-02 15:04", "2006-01-02 15:04:05"} {
		if parsed, err := time.ParseInLocation(layout, value, time.Local); err == nil {
			return parsed, nil
		}
	}
	return time.Time{}, strconv.ErrSyntax
}
func validDate(value string) bool    { _, err := time.Parse("2006-01-02", value); return err == nil }
func trimFloat(value float64) string { return strconv.FormatFloat(value, 'f', -1, 64) }
func unauthenticated(w http.ResponseWriter) {
	out(w, map[string]any{"code": 401, "msg": "登录已过期"})
}
func out(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}

type CalendarEvent struct {
	ID              int64  `json:"id"`
	Title           string `json:"title"`
	Start           string `json:"start"`
	End             string `json:"end"`
	BackgroundColor string `json:"backgroundColor"`
	BorderColor     string `json:"borderColor"`
}
