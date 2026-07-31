package productionprocedure

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/procedure/", h.list)
	mux.HandleFunc("POST /production/api/procedure/", h.create)
	mux.HandleFunc("PUT /production/api/procedure/{id}/", h.update)
	mux.HandleFunc("DELETE /production/api/procedure/{id}/", h.delete)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.List(r.Context())
	if err != nil {
		write(w, 1, "获取工序失败", []Procedure{})
		return
	}
	write(w, 0, "success", values)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	input, ok := parse(r)
	if !ok {
		write(w, 1, "工序参数错误", nil)
		return
	}
	id, err := h.store.Create(r.Context(), input)
	if err != nil {
		write(w, 1, "创建工序失败", nil)
		return
	}
	write(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	input, ok := parse(r)
	if !valid || !ok || h.store.Update(r.Context(), id, input) != nil {
		write(w, 1, "更新工序失败", nil)
		return
	}
	write(w, 0, "更新成功", map[string]int64{"id": id})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	if !valid || h.store.Delete(r.Context(), id) != nil {
		write(w, 1, "删除工序失败", nil)
		return
	}
	write(w, 0, "删除成功", nil)
}
func parse(r *http.Request) (Input, bool) {
	var value Input
	if json.NewDecoder(r.Body).Decode(&value) != nil {
		return Input{}, false
	}
	value.Name = strings.TrimSpace(value.Name)
	value.Code = strings.TrimSpace(value.Code)
	value.Description = strings.TrimSpace(value.Description)
	if value.Name == "" || value.Code == "" || value.StandardTime < 0 || value.CostPerHour < 0 || value.DepartmentID < 0 || value.Sort < 0 || (value.Status != 0 && value.Status != 1) {
		return Input{}, false
	}
	return value, true
}
func routeID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func write(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
