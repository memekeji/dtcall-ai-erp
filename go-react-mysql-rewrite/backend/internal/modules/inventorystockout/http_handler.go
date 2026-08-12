package inventorystockout

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct {
	store Store
	actor func(*http.Request) (int64, bool)
}
type Option func(*Handler)

func WithActor(fn func(*http.Request) (int64, bool)) Option { return func(h *Handler) { h.actor = fn } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /inventory/api/stockout/", h.list)
	mux.HandleFunc("POST /inventory/api/stockout/", h.create)
	mux.HandleFunc("GET /inventory/api/stockout/{id}/", h.get)
	mux.HandleFunc("PUT /inventory/api/stockout/{id}/", h.update)
	mux.HandleFunc("POST /inventory/api/stockout/{id}/check/", h.check)
	mux.HandleFunc("POST /inventory/api/stockout/{id}/stock/", h.stock)
	mux.HandleFunc("POST /inventory/api/stockout/{id}/cancel/", h.cancel)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	status, _ := strconv.Atoi(r.URL.Query().Get("status"))
	items, err := h.store.List(r.Context(), ListFilter{Status: status, StockOutType: r.URL.Query().Get("stock_out_type")})
	if err != nil {
		out(w, 1, "出库单加载失败", []Order{})
		return
	}
	out(w, 0, "success", items)
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok {
		out(w, 1, "出库单不存在", nil)
		return
	}
	item, err := h.store.Get(r.Context(), id)
	if err != nil {
		out(w, 1, "出库单不存在", nil)
		return
	}
	out(w, 0, "success", item)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	input, msg := decode(r)
	if msg != "" {
		out(w, 1, msg, nil)
		return
	}
	if input.Code == "" {
		input.Code = "OUT" + strconv.FormatInt(time.Now().UnixMilli(), 10)
	}
	id, err := h.store.Create(r.Context(), input)
	if err != nil {
		out(w, 1, "创建出库单失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	input, msg := decode(r)
	if !ok || msg != "" {
		out(w, 1, msgOr(msg, "出库单参数错误"), nil)
		return
	}
	if err := h.store.Update(r.Context(), id, input); err != nil {
		out(w, 1, "更新出库单失败", nil)
		return
	}
	out(w, 0, "更新成功", map[string]int64{"id": id})
}
func (h Handler) check(w http.ResponseWriter, r *http.Request) {
	h.transition(w, r, "审核成功", func(id, actor int64) error { return h.store.Check(r.Context(), id, actor) })
}
func (h Handler) stock(w http.ResponseWriter, r *http.Request) {
	h.transition(w, r, "出库成功", func(id, actor int64) error { return h.store.Stock(r.Context(), id, actor) })
}
func (h Handler) cancel(w http.ResponseWriter, r *http.Request) {
	h.transition(w, r, "出库单已取消", func(id, actor int64) error { return h.store.Cancel(r.Context(), id, actor) })
}
func (h Handler) transition(w http.ResponseWriter, r *http.Request, msg string, fn func(int64, int64) error) {
	id, ok := pathID(r)
	if !ok {
		out(w, 1, "出库单不存在", nil)
		return
	}
	actor := int64(0)
	if h.actor != nil {
		actor, _ = h.actor(r)
	}
	if err := fn(id, actor); err != nil {
		if err == ErrInsufficientStock {
			out(w, 1, "可用库存不足", nil)
			return
		}
		out(w, 1, "出库单状态不允许该操作", nil)
		return
	}
	out(w, 0, msg, nil)
}
func decode(r *http.Request) (Input, string) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return v, "请求数据格式错误"
	}
	v.Code = strings.TrimSpace(v.Code)
	v.StockOutType = strings.TrimSpace(v.StockOutType)
	v.Remark = strings.TrimSpace(v.Remark)
	if typeDisplay(v.StockOutType) == "" || v.WarehouseID <= 0 || len(v.Items) == 0 {
		return v, "出库单参数错误"
	}
	for i := range v.Items {
		v.Items[i].BatchNumber = strings.TrimSpace(v.Items[i].BatchNumber)
		if v.Items[i].ItemID <= 0 || v.Items[i].Quantity <= 0 {
			return v, "出库明细参数错误"
		}
		v.Items[i].Amount = v.Items[i].Quantity * v.Items[i].UnitCost
	}
	return v, ""
}
func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func msgOr(value, fallback string) string {
	if value != "" {
		return value
	}
	return fallback
}
func out(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
