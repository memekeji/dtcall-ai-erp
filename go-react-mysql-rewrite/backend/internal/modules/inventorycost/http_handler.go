package inventorycost

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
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
	mux.HandleFunc("GET /inventory/api/cost-adjustment/", h.list)
	mux.HandleFunc("POST /inventory/api/cost-adjustment/", h.create)
	mux.HandleFunc("POST /inventory/api/cost-adjustment/{id}/approve/", h.approve)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		out(w, 1, "成本调整单加载失败", []Adjustment{})
		return
	}
	out(w, 0, "success", items)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var value Input
	if json.NewDecoder(r.Body).Decode(&value) != nil || value.InventoryID <= 0 || value.NewUnitCost < 0 {
		out(w, 1, "成本调整参数错误", nil)
		return
	}
	value.Remark = strings.TrimSpace(value.Remark)
	id, err := h.store.Create(r.Context(), value, h.currentActor(r))
	if err != nil {
		out(w, 1, "创建成本调整单失败", nil)
		return
	}
	out(w, 0, "成本调整单已提交审批", map[string]int64{"id": id})
}
func (h Handler) approve(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id <= 0 || h.store.Approve(r.Context(), id, h.currentActor(r)) != nil {
		out(w, 1, "成本调整单状态不允许审批", nil)
		return
	}
	out(w, 0, "成本调整已审批并生效", nil)
}
func (h Handler) currentActor(r *http.Request) int64 {
	if h.actor == nil {
		return 0
	}
	id, _ := h.actor(r)
	return id
}
func out(w http.ResponseWriter, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
