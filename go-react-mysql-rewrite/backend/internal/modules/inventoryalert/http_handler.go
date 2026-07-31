package inventoryalert

import (
	"encoding/json"
	"net/http"
	"strconv"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /inventory/api/alert/", h.list)
	m.HandleFunc("POST /inventory/api/alert/{id}/handle/", h.handle)
	m.HandleFunc("POST /inventory/api/alert/scan/run/", h.scan)
}
func (h Handler) scan(w http.ResponseWriter, r *http.Request) {
	created, err := h.store.Scan(r.Context())
	if err != nil {
		out(w, 1, "库存预警扫描失败", nil)
		return
	}
	out(w, 0, "扫描完成", map[string]int{"created": created})
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	status, _ := strconv.Atoi(r.URL.Query().Get("status"))
	v, e := h.store.List(r.Context(), Filter{AlertType: r.URL.Query().Get("alert_type"), Status: status})
	if e != nil {
		out(w, 1, "库存预警加载失败", []Alert{})
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) handle(w http.ResponseWriter, r *http.Request) {
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	var v struct {
		Status int `json:"status"`
	}
	if e != nil || json.NewDecoder(r.Body).Decode(&v) != nil || (v.Status != 2 && v.Status != 3) || h.store.Handle(r.Context(), id, v.Status, 0) != nil {
		out(w, 1, "预警处理失败", nil)
		return
	}
	out(w, 0, "处理成功", nil)
}
func out(w http.ResponseWriter, c int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
