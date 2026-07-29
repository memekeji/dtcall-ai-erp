package inventorylocation

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(s Store) Handler { return Handler{s} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /inventory/api/location/", h.list)
	m.HandleFunc("POST /inventory/api/location/", h.create)
	m.HandleFunc("GET /inventory/api/location/{id}/", h.get)
	m.HandleFunc("PUT /inventory/api/location/{id}/", h.update)
	m.HandleFunc("DELETE /inventory/api/location/{id}/", h.delete)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	wid, _ := strconv.ParseInt(r.URL.Query().Get("warehouse_id"), 10, 64)
	v, e := h.store.List(r.Context(), wid)
	if e != nil {
		out(w, map[string]any{"code": 1, "data": []Location{}})
		return
	}
	o := append([]Location(nil), v...)
	for i := range o {
		o[i].LocationType = typeName(o[i].LocationType)
		o[i].StatusDisplay = statusName(o[i].Status)
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": o, "count": len(o)})
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	id, ok := id(r)
	if !ok {
		out(w, map[string]any{"code": 1, "msg": "库位不存在"})
		return
	}
	v, e := h.store.Get(r.Context(), id)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "库位不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": v})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	v, msg := input(r)
	if msg != "" {
		out(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	x, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "创建成功", "data": map[string]int64{"id": x.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	x, ok := id(r)
	v, msg := input(r)
	if !ok || msg != "" || v.ParentID == x {
		out(w, map[string]any{"code": 1, "msg": "库位参数错误"})
		return
	}
	if h.store.Update(r.Context(), x, v) != nil {
		out(w, map[string]any{"code": 1, "msg": "更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "更新成功", "data": map[string]int64{"id": x}})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	x, ok := id(r)
	if !ok {
		out(w, map[string]any{"code": 1, "msg": "库位不存在"})
		return
	}
	e := h.store.Delete(r.Context(), x)
	if errors.Is(e, ErrHasChildren) {
		out(w, map[string]any{"code": 1, "msg": "该库位下有子库位，无法删除"})
		return
	}
	if errors.Is(e, ErrHasInventory) {
		out(w, map[string]any{"code": 1, "msg": "该库位下有库存记录，无法删除"})
		return
	}
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func input(r *http.Request) (Input, string) {
	var v struct {
		WarehouseID  int64   `json:"warehouse_id"`
		ParentID     int64   `json:"parent_id"`
		Name         string  `json:"name"`
		Code         string  `json:"code"`
		LocationType string  `json:"location_type"`
		Capacity     float64 `json:"capacity"`
		Status       *int    `json:"status"`
		Sort         int     `json:"sort"`
	}
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return Input{}, "请求数据格式错误"
	}
	s := 1
	if v.Status != nil {
		s = *v.Status
	}
	x := Input{v.WarehouseID, v.ParentID, strings.TrimSpace(v.Name), strings.TrimSpace(v.Code), v.LocationType, v.Capacity, s, v.Sort}
	if x.WarehouseID < 1 || x.Name == "" || x.Code == "" || x.Capacity < 0 || !map[string]bool{"area": true, "shelf": true, "layer": true, "bin": true}[x.LocationType] || s < 0 || s > 1 {
		return Input{}, "库位参数错误"
	}
	return x, ""
}
func id(r *http.Request) (int64, bool) {
	v, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return v, e == nil && v > 0
}
func typeName(v string) string {
	return map[string]string{"area": "区域", "shelf": "货架", "layer": "层", "bin": "货位"}[v]
}
func statusName(v int) string {
	if v == 1 {
		return "启用"
	}
	return "禁用"
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
