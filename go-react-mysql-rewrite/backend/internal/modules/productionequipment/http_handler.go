package productionequipment

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(s Store) Handler { return Handler{s} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /production/api/equipment/", h.list)
	m.HandleFunc("POST /production/api/equipment/", h.create)
	m.HandleFunc("PUT /production/api/equipment/{id}/", h.update)
	m.HandleFunc("DELETE /production/api/equipment/{id}/", h.delete)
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
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
