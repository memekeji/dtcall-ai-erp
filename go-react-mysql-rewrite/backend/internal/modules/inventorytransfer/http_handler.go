package inventorytransfer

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
	mux.HandleFunc("GET /inventory/api/transfer/", h.list)
	mux.HandleFunc("POST /inventory/api/transfer/", h.create)
	mux.HandleFunc("GET /inventory/api/transfer/{id}/", h.get)
	mux.HandleFunc("POST /inventory/api/transfer/{id}/check/", h.check)
	mux.HandleFunc("POST /inventory/api/transfer/{id}/execute/", h.execute)
	mux.HandleFunc("POST /inventory/api/transfer/{id}/cancel/", h.cancel)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	status, _ := strconv.Atoi(r.URL.Query().Get("status"))
	items, err := h.store.List(r.Context(), ListFilter{Status: status})
	if err != nil {
		out(w, 1, "调拨单加载失败", []Order{})
		return
	}
	out(w, 0, "success", items)
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok {
		out(w, 1, "调拨单不存在", nil)
		return
	}
	item, err := h.store.Get(r.Context(), id)
	if err != nil {
		out(w, 1, "调拨单不存在", nil)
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
		input.Code = "TR" + strconv.FormatInt(time.Now().UnixMilli(), 10)
	}
	id, err := h.store.Create(r.Context(), input)
	if err != nil {
		out(w, 1, "创建调拨单失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) check(w http.ResponseWriter, r *http.Request) {
	h.transition(w, r, "审核成功", func(id, actor int64) error { return h.store.Check(r.Context(), id, actor) })
}
func (h Handler) execute(w http.ResponseWriter, r *http.Request) {
	h.transition(w, r, "调拨完成", func(id, actor int64) error { return h.store.Execute(r.Context(), id, actor) })
}
func (h Handler) cancel(w http.ResponseWriter, r *http.Request) {
	h.transition(w, r, "调拨单已取消", func(id, actor int64) error { return h.store.Cancel(r.Context(), id, actor) })
}
func (h Handler) transition(w http.ResponseWriter, r *http.Request, msg string, fn func(int64, int64) error) {
	id, ok := pathID(r)
	if !ok {
		out(w, 1, "调拨单不存在", nil)
		return
	}
	actor := int64(0)
	if h.actor != nil {
		actor, _ = h.actor(r)
	}
	if fn(id, actor) != nil {
		out(w, 1, "调拨单状态不允许该操作", nil)
		return
	}
	out(w, 0, msg, nil)
}
func decode(r *http.Request) (Input, string) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return v, "请求数据格式错误"
	}
	v.Remark = strings.TrimSpace(v.Remark)
	if v.FromWarehouseID <= 0 || v.ToWarehouseID <= 0 || v.FromWarehouseID == v.ToWarehouseID || len(v.Items) == 0 {
		return v, "调拨单参数错误"
	}
	for i := range v.Items {
		if v.Items[i].ItemID <= 0 || v.Items[i].Quantity <= 0 {
			return v, "调拨明细参数错误"
		}
		v.Items[i].Amount = v.Items[i].Quantity * v.Items[i].UnitCost
	}
	return v, ""
}
func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func out(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
