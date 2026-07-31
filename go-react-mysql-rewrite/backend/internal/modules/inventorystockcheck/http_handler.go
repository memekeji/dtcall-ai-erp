package inventorystockcheck

import (
	"encoding/json"
	"net/http"
	"strconv"
)

type Handler struct { store Store; actor func(*http.Request) (int64, bool) }

type Option func(*Handler)
func WithActor(fn func(*http.Request) (int64, bool)) Option { return func(h *Handler) { h.actor = fn } }
func NewHandler(store Store, options ...Option) Handler { h := Handler{store: store}; for _, option := range options { option(&h) }; return h }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /inventory/api/check/", h.list)
	m.HandleFunc("POST /inventory/api/check/", h.create)
	m.HandleFunc("GET /inventory/api/check/{id}/", h.get)
	m.HandleFunc("POST /inventory/api/check/{id}/complete/", h.complete)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, e := h.store.List(r.Context(), Filter{})
	if e != nil {
		out(w, 1, "盘点单加载失败", []Order{})
		return
	}
	out(w, 0, "success", items)
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	id, ok := id(r)
	if !ok {
		out(w, 1, "盘点单不存在", nil)
		return
	}
	v, e := h.store.Get(r.Context(), id)
	if e != nil {
		out(w, 1, "盘点单不存在", nil)
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil || v.WarehouseID <= 0 || len(v.Items) == 0 {
		out(w, 1, "盘点单参数错误", nil)
		return
	}
	for i := range v.Items {
		if v.Items[i].ItemID <= 0 {
			out(w, 1, "盘点明细参数错误", nil)
			return
		}
		v.Items[i].Difference = v.Items[i].ActualQuantity - v.Items[i].SystemQuantity
	}
	key, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, 1, "创建盘点单失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": key})
}
func (h Handler) complete(w http.ResponseWriter, r *http.Request) {
	key, ok := id(r)
	actor := int64(0); if h.actor != nil { actor, _ = h.actor(r) }
	if !ok || h.store.Complete(r.Context(), key, actor) != nil {
		out(w, 1, "盘点单状态不允许完成", nil)
		return
	}
	out(w, 0, "盘点完成", nil)
}
func id(r *http.Request) (int64, bool) {
	v, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return v, e == nil && v > 0
}
func out(w http.ResponseWriter, c int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
