package productionmaterialrequest

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/material-request/", h.list)
	mux.HandleFunc("POST /production/api/material-request/", h.create)
	mux.HandleFunc("POST /production/api/material-request/{id}/review/", h.transition("review"))
	mux.HandleFunc("POST /production/api/material-request/{id}/cancel/", h.transition("cancel"))
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.List(r.Context())
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "领料申请加载失败", []Request{})
		return
	}
	write(w, http.StatusOK, 0, "success", values)
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var input Input
	if json.NewDecoder(r.Body).Decode(&input) != nil || !validInput(&input) {
		write(w, http.StatusBadRequest, 1, "领料申请参数错误", nil)
		return
	}
	id, err := h.store.Create(r.Context(), input)
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "创建领料申请失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "创建成功", map[string]int64{"id": id})
}

func (h Handler) transition(action string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
		if err != nil || id < 1 || h.store.Transition(r.Context(), id, action) != nil {
			write(w, http.StatusBadRequest, 1, "领料申请状态不允许该操作", nil)
			return
		}
		write(w, http.StatusOK, 0, "操作成功", nil)
	}
}

func validInput(input *Input) bool {
	input.Code, input.RequestDate, input.Description = strings.TrimSpace(input.Code), strings.TrimSpace(input.RequestDate), strings.TrimSpace(input.Description)
	if input.ProductionPlanID < 1 || len(input.Items) == 0 {
		return false
	}
	if input.RequestDate != "" {
		if _, err := time.Parse("2006-01-02", input.RequestDate); err != nil {
			return false
		}
	}
	for index := range input.Items {
		item := &input.Items[index]
		item.MaterialCode, item.MaterialName, item.Specification, item.Unit, item.Remark = strings.TrimSpace(item.MaterialCode), strings.TrimSpace(item.MaterialName), strings.TrimSpace(item.Specification), strings.TrimSpace(item.Unit), strings.TrimSpace(item.Remark)
		if item.ItemID < 1 || item.RequestQuantity <= 0 || item.UnitCost < 0 {
			return false
		}
		item.Amount = item.RequestQuantity * item.UnitCost
	}
	return true
}

func write(w http.ResponseWriter, status, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
