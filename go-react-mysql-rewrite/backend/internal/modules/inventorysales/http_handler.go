package inventorysales

import (
	"context"
	"encoding/json"
	"net/http"
	"strconv"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /inventory/api/sales/", h.list)
	m.HandleFunc("POST /inventory/api/sales/", h.create)
	m.HandleFunc("GET /inventory/api/sales/{id}/", h.get)
	m.HandleFunc("POST /inventory/api/sales/{id}/review/", h.review)
	m.HandleFunc("POST /inventory/api/sales/{id}/ship/", h.ship)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.List(r.Context(), Filter{})
	if e != nil {
		out(w, 1, "销售单加载失败", []Order{})
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	key, ok := id(r)
	if !ok {
		out(w, 1, "销售单不存在", nil)
		return
	}
	v, e := h.store.Get(r.Context(), key)
	if e != nil {
		out(w, 1, "销售单不存在", nil)
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil || v.CustomerID <= 0 || v.WarehouseID <= 0 || len(v.Items) == 0 {
		out(w, 1, "销售单参数错误", nil)
		return
	}
	for i := range v.Items {
		if v.Items[i].ItemID <= 0 || v.Items[i].Quantity <= 0 {
			out(w, 1, "销售明细参数错误", nil)
			return
		}
		v.Items[i].Amount = v.Items[i].Quantity * v.Items[i].UnitPrice
	}
	key, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, 1, "创建销售单失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": key})
}
func (h Handler) review(w http.ResponseWriter, r *http.Request) {
	h.action(w, r, "审核成功", h.store.Review)
}
func (h Handler) ship(w http.ResponseWriter, r *http.Request) {
	h.action(w, r, "已生成待审核出库单", h.store.Ship)
}
func (h Handler) action(w http.ResponseWriter, r *http.Request, msg string, fn func(context.Context, int64, int64) error) {
	key, ok := id(r)
	if !ok || fn(r.Context(), key, 0) != nil {
		out(w, 1, "销售单状态不允许该操作", nil)
		return
	}
	out(w, 0, msg, nil)
}
func id(r *http.Request) (int64, bool) {
	v, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return v, e == nil && v > 0
}
func out(w http.ResponseWriter, c int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
