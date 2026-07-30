package productionroute

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/procedure-set/", h.listProcedureSets)
	mux.HandleFunc("POST /production/api/procedure-set/", h.createProcedureSet)
	mux.HandleFunc("PUT /production/api/procedure-set/{id}/", h.updateProcedureSet)
	mux.HandleFunc("DELETE /production/api/procedure-set/{id}/", h.deleteProcedureSet)
	mux.HandleFunc("GET /production/api/process-route/", h.listProcessRoutes)
	mux.HandleFunc("POST /production/api/process-route/", h.createProcessRoute)
	mux.HandleFunc("PUT /production/api/process-route/{id}/", h.updateProcessRoute)
	mux.HandleFunc("DELETE /production/api/process-route/{id}/", h.deleteProcessRoute)
	mux.HandleFunc("POST /production/api/process-route/{id}/audit/", h.auditProcessRoute)
	mux.HandleFunc("POST /production/api/process-route/{id}/copy/", h.copyProcessRoute)
}
func (h Handler) listProcedureSets(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.ListProcedureSets(r.Context())
	if err != nil {
		write(w, 1, "获取工序集失败", []ProcedureSet{})
		return
	}
	write(w, 0, "success", values)
}
func (h Handler) createProcedureSet(w http.ResponseWriter, r *http.Request) {
	value, ok := parseSet(r)
	if !ok {
		write(w, 1, "工序集参数错误", nil)
		return
	}
	id, err := h.store.CreateProcedureSet(r.Context(), value)
	if err != nil {
		write(w, 1, "创建工序集失败", nil)
		return
	}
	write(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) updateProcedureSet(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	value, ok := parseSet(r)
	if !valid || !ok || h.store.UpdateProcedureSet(r.Context(), id, value) != nil {
		write(w, 1, "更新工序集失败", nil)
		return
	}
	write(w, 0, "更新成功", nil)
}
func (h Handler) deleteProcedureSet(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	if !valid || h.store.DeleteProcedureSet(r.Context(), id) != nil {
		write(w, 1, "删除工序集失败", nil)
		return
	}
	write(w, 0, "删除成功", nil)
}
func (h Handler) listProcessRoutes(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.ListProcessRoutes(r.Context())
	if err != nil {
		write(w, 1, "获取工艺路线失败", []ProcessRoute{})
		return
	}
	write(w, 0, "success", values)
}
func (h Handler) createProcessRoute(w http.ResponseWriter, r *http.Request) {
	value, ok := parseRoute(r)
	if !ok {
		write(w, 1, "工艺路线参数错误", nil)
		return
	}
	id, err := h.store.CreateProcessRoute(r.Context(), value)
	if err != nil {
		write(w, 1, "创建工艺路线失败", nil)
		return
	}
	write(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) updateProcessRoute(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	value, ok := parseRoute(r)
	if !valid || !ok || h.store.UpdateProcessRoute(r.Context(), id, value) != nil {
		write(w, 1, "更新工艺路线失败", nil)
		return
	}
	write(w, 0, "更新成功", nil)
}
func (h Handler) deleteProcessRoute(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	if !valid || h.store.DeleteProcessRoute(r.Context(), id) != nil {
		write(w, 1, "删除工艺路线失败", nil)
		return
	}
	write(w, 0, "删除成功", nil)
}
func (h Handler) auditProcessRoute(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	if !valid || h.store.AuditProcessRoute(r.Context(), id) != nil {
		write(w, 1, "审核工艺路线失败", nil)
		return
	}
	write(w, 0, "审核成功", nil)
}
func (h Handler) copyProcessRoute(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	if !valid {
		write(w, 1, "复制工艺路线失败", nil)
		return
	}
	copied, err := h.store.CopyProcessRoute(r.Context(), id)
	if err != nil {
		write(w, 1, "复制工艺路线失败", nil)
		return
	}
	write(w, 0, "复制成功", map[string]int64{"id": copied})
}
func parseSet(r *http.Request) (ProcedureSetInput, bool) {
	var value ProcedureSetInput
	if json.NewDecoder(r.Body).Decode(&value) != nil {
		return value, false
	}
	value.Name, value.Code, value.Description = strings.TrimSpace(value.Name), strings.TrimSpace(value.Code), strings.TrimSpace(value.Description)
	if value.Status != 0 && value.Status != 1 {
		return value, false
	}
	return value, validItems(value.Name, value.Code, value.Status, value.Items)
}
func parseRoute(r *http.Request) (ProcessRouteInput, bool) {
	var value ProcessRouteInput
	if json.NewDecoder(r.Body).Decode(&value) != nil {
		return value, false
	}
	value.Name, value.Code, value.Description, value.Version = strings.TrimSpace(value.Name), strings.TrimSpace(value.Code), strings.TrimSpace(value.Description), strings.TrimSpace(value.Version)
	if value.Version == "" {
		value.Version = "1.0"
	}
	if value.ProductID < 0 || value.Status < 1 || value.Status > 5 {
		return value, false
	}
	return value, validItems(value.Name, value.Code, value.Status, value.Items)
}
func validItems(name, code string, status int, items []ProcedureItem) bool {
	if name == "" || code == "" || status < 0 || status > 5 || len(items) == 0 {
		return false
	}
	sequences, procedures := map[int]bool{}, map[int64]bool{}
	for index := range items {
		item := &items[index]
		item.Workstation, item.WorkInstruction, item.QualityCheckPoints = strings.TrimSpace(item.Workstation), strings.TrimSpace(item.WorkInstruction), strings.TrimSpace(item.QualityCheckPoints)
		if item.ProcedureID <= 0 || item.Sequence <= 0 || item.EstimatedTime < 0 || item.CycleTime < 0 || sequences[item.Sequence] || procedures[item.ProcedureID] {
			return false
		}
		sequences[item.Sequence], procedures[item.ProcedureID] = true, true
	}
	return true
}
func routeID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func write(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
