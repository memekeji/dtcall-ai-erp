package productionequipment

import (
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct {
	store       Store
	currentUser func(*http.Request) (int64, bool)
	streamEvery time.Duration
}
type HandlerOption func(*Handler)

func WithCurrentUser(currentUser func(*http.Request) (int64, bool)) HandlerOption {
	return func(handler *Handler) { handler.currentUser = currentUser }
}
func WithMonitorStreamInterval(interval time.Duration) HandlerOption {
	return func(handler *Handler) {
		if interval > 0 {
			handler.streamEvery = interval
		}
	}
}

func NewHandler(s Store, opts ...HandlerOption) Handler {
	handler := Handler{store: s, streamEvery: 5 * time.Second}
	for _, option := range opts {
		option(&handler)
	}
	return handler
}
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /production/api/equipment/", h.list)
	m.HandleFunc("POST /production/api/equipment/", h.create)
	m.HandleFunc("PUT /production/api/equipment/{id}/", h.update)
	m.HandleFunc("DELETE /production/api/equipment/{id}/", h.delete)
	m.HandleFunc("GET /production/api/monitor/realtime/", h.monitor)
	m.HandleFunc("GET /production/api/monitor/stream/", h.stream)
	m.HandleFunc("GET /production/api/monitor/status/{id}/", h.status)
	m.HandleFunc("GET /production/api/monitor/data/{id}/", h.history)
	m.HandleFunc("GET /production/api/monitor/oee/{id}/", h.oee)
	m.HandleFunc("GET /production/api/monitor/progress/", h.progress)
	m.HandleFunc("GET /production/api/monitor/progress/{id}/", h.progress)
	m.HandleFunc("GET /production/api/alert/", h.alerts)
	m.HandleFunc("POST /production/api/alert/acknowledge/{id}/", h.acknowledge)
}
func (h Handler) stream(w http.ResponseWriter, r *http.Request) {
	flusher, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "当前响应不支持实时流", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	state := monitorStreamState{equipment: map[int64]string{}, alerts: map[string]string{}}
	for {
		changed, err := h.streamSnapshot(w, &state, r)
		if err != nil {
			return
		}
		if !changed {
			if _, err := fmt.Fprint(w, ": heartbeat\n\n"); err != nil {
				return
			}
		}
		flusher.Flush()
		if state.initialized {
			break
		}
	}
	ticker := time.NewTicker(h.streamEvery)
	defer ticker.Stop()
	for {
		select {
		case <-r.Context().Done():
			return
		case <-ticker.C:
			changed, err := h.streamSnapshot(w, &state, r)
			if err != nil {
				return
			}
			if !changed {
				if _, err := fmt.Fprint(w, ": heartbeat\n\n"); err != nil {
					return
				}
			}
			flusher.Flush()
		}
	}
}

type monitorStreamState struct {
	equipment   map[int64]string
	alerts      map[string]string
	initialized bool
}

func (h Handler) streamSnapshot(w http.ResponseWriter, state *monitorStreamState, r *http.Request) (bool, error) {
	items, err := h.store.Monitor(r.Context())
	if err != nil {
		return false, writeSSE(w, "monitor_error", map[string]string{"message": "获取实时监控失败"})
	}
	changed := false
	for _, item := range items {
		payload := map[string]any{"equipment_id": item.Equipment.ID, "data": item, "timestamp": time.Now().Format(time.RFC3339)}
		signature, err := json.Marshal(item)
		if err != nil {
			return false, err
		}
		if state.equipment[item.Equipment.ID] == string(signature) {
			continue
		}
		if err := writeSSE(w, "equipment_update", payload); err != nil {
			return false, err
		}
		state.equipment[item.Equipment.ID] = string(signature)
		changed = true
	}
	alerts, err := h.store.Alerts(r.Context(), AlertFilter{})
	if err != nil {
		return false, writeSSE(w, "monitor_error", map[string]string{"message": "获取告警失败"})
	}
	for _, alert := range alerts {
		signature, err := json.Marshal(alert)
		if err != nil {
			return false, err
		}
		if state.alerts[alert.ID] == string(signature) {
			continue
		}
		if err := writeSSE(w, "alert_notification", alert); err != nil {
			return false, err
		}
		state.alerts[alert.ID] = string(signature)
		changed = true
	}
	state.initialized = true
	return changed, nil
}

func writeSSE(w http.ResponseWriter, event string, payload any) error {
	data, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	_, err = fmt.Fprintf(w, "event: %s\ndata: %s\n\n", event, data)
	return err
}
func (h Handler) monitor(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.Monitor(r.Context())
	if err != nil {
		out(w, 1, "获取实时监控失败", []MonitorStatus{})
		return
	}
	out(w, 0, "success", values)
}
func (h Handler) status(w http.ResponseWriter, r *http.Request) {
	equipmentID, ok := id(r)
	if !ok {
		out(w, 1, "设备参数错误", nil)
		return
	}
	value, err := h.store.Status(r.Context(), equipmentID)
	if err != nil {
		out(w, 1, "获取设备状态失败", nil)
		return
	}
	outNamed(w, 0, "success", value, "status")
}
func (h Handler) history(w http.ResponseWriter, r *http.Request) {
	equipmentID, ok := id(r)
	if !ok {
		out(w, 1, "设备参数错误", nil)
		return
	}
	limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
	if limit < 1 || limit > 500 {
		limit = 500
	}
	values, err := h.store.History(r.Context(), equipmentID, HistoryFilter{MetricName: strings.TrimSpace(r.URL.Query().Get("metric_name")), StartTime: r.URL.Query().Get("start_time"), EndTime: r.URL.Query().Get("end_time"), Limit: limit})
	if err != nil {
		out(w, 1, "获取设备历史数据失败", []DataPoint{})
		return
	}
	outNamed(w, 0, "success", values, "history")
}
func (h Handler) oee(w http.ResponseWriter, r *http.Request) {
	equipmentID, ok := id(r)
	if !ok {
		out(w, 1, "设备参数错误", nil)
		return
	}
	value, err := h.store.OEE(r.Context(), equipmentID, DateRange{Start: r.URL.Query().Get("start_date"), End: r.URL.Query().Get("end_date")})
	if err != nil {
		out(w, 1, "获取设备OEE失败", nil)
		return
	}
	outNamed(w, 0, "success", value, "oee")
}
func (h Handler) progress(w http.ResponseWriter, r *http.Request) {
	planID, _ := strconv.ParseInt(r.URL.Query().Get("plan_id"), 10, 64)
	taskID, _ := strconv.ParseInt(r.URL.Query().Get("task_id"), 10, 64)
	if pathID, ok := id(r); ok {
		planID = pathID
	}
	if planID < 1 && taskID < 1 {
		out(w, 1, "请指定计划或任务", nil)
		return
	}
	value, err := h.store.Progress(r.Context(), ProgressFilter{PlanID: planID, TaskID: taskID})
	if err != nil {
		out(w, 1, "获取生产进度失败", nil)
		return
	}
	outNamed(w, 0, "success", value, "progress")
}
func (h Handler) alerts(w http.ResponseWriter, r *http.Request) {
	equipmentID, _ := strconv.ParseInt(r.URL.Query().Get("equipment_id"), 10, 64)
	values, err := h.store.Alerts(r.Context(), AlertFilter{EquipmentID: equipmentID, Severity: strings.TrimSpace(r.URL.Query().Get("severity")), TimeRange: strings.TrimSpace(r.URL.Query().Get("time_range"))})
	if err != nil {
		out(w, 1, "获取告警失败", []Alert{})
		return
	}
	outNamed(w, 0, "success", values, "alerts")
}
func (h Handler) acknowledge(w http.ResponseWriter, r *http.Request) {
	alertID := strings.TrimSpace(r.PathValue("id"))
	userID := int64(0)
	if h.currentUser != nil {
		userID, _ = h.currentUser(r)
	}
	if alertID == "" || h.store.Acknowledge(r.Context(), alertID, userID) != nil {
		out(w, 1, "确认告警失败", nil)
		return
	}
	outSuccess(w, "确认成功", nil)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.List(r.Context())
	if e != nil {
		out(w, 1, "获取设备失败", []Equipment{})
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	v, ok := input(r)
	if !ok {
		out(w, 1, "设备参数错误", nil)
		return
	}
	id, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, 1, "创建设备失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, valid := id(r)
	v, ok := input(r)
	if !valid || !ok || h.store.Update(r.Context(), id, v) != nil {
		out(w, 1, "更新设备失败", nil)
		return
	}
	out(w, 0, "更新成功", map[string]int64{"id": id})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	v, ok := id(r)
	if !ok || h.store.Delete(r.Context(), v) != nil {
		out(w, 1, "删除设备失败", nil)
		return
	}
	out(w, 0, "删除成功", nil)
}
func input(r *http.Request) (Input, bool) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return Input{}, false
	}
	v.Name = strings.TrimSpace(v.Name)
	v.Code = strings.TrimSpace(v.Code)
	if v.Name == "" || v.Code == "" || v.Status < 1 || v.Status > 4 || v.MaintenanceCycle < 0 {
		return Input{}, false
	}
	return v, true
}
func id(r *http.Request) (int64, bool) {
	v, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return v, e == nil && v > 0
}
func out(w http.ResponseWriter, c int, msg string, data any) {
	outNamed(w, c, msg, data, "")
}
func outNamed(w http.ResponseWriter, c int, msg string, data any, field string) {
	w.Header().Set("Content-Type", "application/json")
	payload := map[string]any{"code": c, "msg": msg, "data": data, "success": c == 0}
	if field != "" {
		payload[field] = data
	}
	_ = json.NewEncoder(w).Encode(payload)
}
func outSuccess(w http.ResponseWriter, msg string, data any) {
	outNamed(w, 0, msg, data, "")
}
