package productionorderchange

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/order-change/", h.list)
	mux.HandleFunc("POST /production/api/order-change/", h.create)
	mux.HandleFunc("POST /production/api/order-change/{id}/review/", h.transition("review"))
	mux.HandleFunc("POST /production/api/order-change/{id}/execute/", h.transition("execute"))
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "生产订单变更加载失败", []Change{})
		return
	}
	write(w, http.StatusOK, 0, "success", items)
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var input Input
	if json.NewDecoder(r.Body).Decode(&input) != nil || !validInput(&input) {
		write(w, http.StatusBadRequest, 1, "生产订单变更参数错误", nil)
		return
	}
	id, err := h.store.Create(r.Context(), input)
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "创建生产订单变更失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "创建成功", map[string]int64{"id": id})
}

func (h Handler) transition(action string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
		if err != nil || id < 1 || h.store.Transition(r.Context(), id, action) != nil {
			write(w, http.StatusBadRequest, 1, "生产订单变更状态不允许该操作", nil)
			return
		}
		write(w, http.StatusOK, 0, "操作成功", nil)
	}
}

func validInput(input *Input) bool {
	input.ChangeType = strings.TrimSpace(input.ChangeType)
	input.ChangeReason = strings.TrimSpace(input.ChangeReason)
	if input.ProductionPlanID < 1 || input.ChangeReason == "" || input.NewValue == nil || len(input.NewValue) == 0 {
		return false
	}
	return input.ChangeType == "quantity" || input.ChangeType == "date" || input.ChangeType == "spec" || input.ChangeType == "other"
}

func write(w http.ResponseWriter, status, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
