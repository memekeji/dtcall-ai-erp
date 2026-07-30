package productionreceipt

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
	mux.HandleFunc("GET /production/api/product-receipt/", h.list)
	mux.HandleFunc("POST /production/api/product-receipt/", h.create)
	mux.HandleFunc("POST /production/api/product-receipt/{id}/review/", h.transition("review"))
	mux.HandleFunc("POST /production/api/product-receipt/{id}/execute/", h.transition("execute"))
	mux.HandleFunc("POST /production/api/product-receipt/{id}/cancel/", h.transition("cancel"))
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.List(r.Context())
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "成品入库单加载失败", []Receipt{})
		return
	}
	write(w, http.StatusOK, 0, "success", values)
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var input Input
	if json.NewDecoder(r.Body).Decode(&input) != nil || !validInput(&input) {
		write(w, http.StatusBadRequest, 1, "成品入库单参数错误", nil)
		return
	}
	id, err := h.store.Create(r.Context(), input)
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "创建成品入库单失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "创建成功", map[string]int64{"id": id})
}

func (h Handler) transition(action string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
		if err != nil || id < 1 || h.store.Transition(r.Context(), id, action) != nil {
			write(w, http.StatusBadRequest, 1, "成品入库单状态不允许该操作", nil)
			return
		}
		write(w, http.StatusOK, 0, "操作成功", nil)
	}
}

func validInput(input *Input) bool {
	input.Code = strings.TrimSpace(input.Code)
	input.ReceiptDate = strings.TrimSpace(input.ReceiptDate)
	input.StorageLocation = strings.TrimSpace(input.StorageLocation)
	input.Remarks = strings.TrimSpace(input.Remarks)
	if input.ProductionPlanID < 0 || input.CompletionReportID < 0 || (input.ProductionPlanID == 0 && input.CompletionReportID == 0) || input.ReceiptQuantity < 0 || input.StorageLocation == "" {
		return false
	}
	if input.CompletionReportID == 0 && input.ReceiptQuantity <= 0 {
		return false
	}
	if input.ReceiptDate == "" {
		return true
	}
	_, err := time.Parse("2006-01-02", input.ReceiptDate)
	return err == nil
}

func write(w http.ResponseWriter, status, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
