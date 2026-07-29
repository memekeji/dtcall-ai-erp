package personaldashboard

import (
	"encoding/json"
	"net/http"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /personal/", h.dashboard)
}

func (h Handler) dashboard(writer http.ResponseWriter, request *http.Request) {
	if h.currentUser == nil {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	userID, ok := h.currentUser(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	now := h.clock()
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	data, err := h.store.Load(request.Context(), userID, today)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "个人办公首页加载失败", "data": Dashboard{TodayRecords: []WorkRecord{}, PendingTasks: []Task{}, RecentNotes: []Note{}}})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "success", "data": data})
}

func writeJSON(writer http.ResponseWriter, value any) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(writer).Encode(value)
}
