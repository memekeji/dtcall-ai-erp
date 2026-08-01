package productionmaterialconfirmation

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
	h.registerConfirmation(mux)
	h.registerConsumption(mux)
}
func (h Handler) registerConfirmation(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/order-material-confirmation/", h.listConfirmations)
	mux.HandleFunc("POST /production/api/order-material-confirmation/", h.createConfirmation)
	mux.HandleFunc("PUT /production/api/order-material-confirmation/{id}/", h.updateConfirmation)
	mux.HandleFunc("DELETE /production/api/order-material-confirmation/{id}/", h.deleteConfirmation)
}
func (h Handler) registerConsumption(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/resource-consumption/", h.listConsumptions)
	mux.HandleFunc("POST /production/api/resource-consumption/", h.createConsumption)
	mux.HandleFunc("PUT /production/api/resource-consumption/{id}/", h.updateConsumption)
	mux.HandleFunc("DELETE /production/api/resource-consumption/{id}/", h.deleteConsumption)
}
func (h Handler) listConfirmations(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.ListConfirmations(r.Context())
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "材料确认加载失败", []Confirmation{})
		return
	}
	write(w, http.StatusOK, 0, "success", values)
}
func (h Handler) listConsumptions(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.ListConsumptions(r.Context())
	if err != nil {
		write(w, http.StatusInternalServerError, 1, "资源消耗加载失败", []Consumption{})
		return
	}
	write(w, http.StatusOK, 0, "success", values)
}
func (h Handler) createConfirmation(w http.ResponseWriter, r *http.Request) {
	var value ConfirmationInput
	if json.NewDecoder(r.Body).Decode(&value) != nil || !validConfirmation(&value) {
		write(w, http.StatusBadRequest, 1, "材料确认参数错误", nil)
		return
	}
	id, err := h.store.CreateConfirmation(r.Context(), value)
	if err != nil {
		write(w, http.StatusBadRequest, 1, "创建材料确认失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) createConsumption(w http.ResponseWriter, r *http.Request) {
	var value ConsumptionInput
	if json.NewDecoder(r.Body).Decode(&value) != nil || !validConsumption(&value) {
		write(w, http.StatusBadRequest, 1, "资源消耗参数错误", nil)
		return
	}
	id, err := h.store.CreateConsumption(r.Context(), value)
	if err != nil {
		write(w, http.StatusBadRequest, 1, "创建资源消耗失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) updateConfirmation(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	var value ConfirmationInput
	if !ok || json.NewDecoder(r.Body).Decode(&value) != nil || !validConfirmation(&value) || h.store.UpdateConfirmation(r.Context(), id, value) != nil {
		write(w, http.StatusBadRequest, 1, "更新材料确认失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "更新成功", map[string]int64{"id": id})
}
func (h Handler) updateConsumption(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	var value ConsumptionInput
	if !ok || json.NewDecoder(r.Body).Decode(&value) != nil || !validConsumption(&value) || h.store.UpdateConsumption(r.Context(), id, value) != nil {
		write(w, http.StatusBadRequest, 1, "更新资源消耗失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "更新成功", map[string]int64{"id": id})
}
func (h Handler) deleteConfirmation(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok || h.store.DeleteConfirmation(r.Context(), id) != nil {
		write(w, http.StatusBadRequest, 1, "删除材料确认失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "删除成功", nil)
}
func (h Handler) deleteConsumption(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok || h.store.DeleteConsumption(r.Context(), id) != nil {
		write(w, http.StatusBadRequest, 1, "删除资源消耗失败", nil)
		return
	}
	write(w, http.StatusOK, 0, "删除成功", nil)
}
func validConfirmation(v *ConfirmationInput) bool {
	v.Remarks = strings.TrimSpace(v.Remarks)
	if v.ProductionPlanID < 1 || v.MaterialIssueID < 1 || v.ConfirmedQuantity <= 0 {
		return false
	}
	return validTime(v.ConfirmTime)
}
func validConsumption(v *ConsumptionInput) bool {
	v.ResourceType = strings.TrimSpace(v.ResourceType)
	v.ResourceName = strings.TrimSpace(v.ResourceName)
	v.Unit = strings.TrimSpace(v.Unit)
	if v.ProductionTaskID < 1 || v.ResourceType == "" || v.ResourceName == "" || v.Unit == "" || v.ConsumedQuantity <= 0 || v.Cost < 0 {
		return false
	}
	return validTime(v.ConsumptionTime)
}
func validTime(value string) bool {
	value = strings.TrimSpace(value)
	if value == "" {
		return true
	}
	_, err := time.Parse(time.RFC3339, value)
	return err == nil
}
func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func write(w http.ResponseWriter, status, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
