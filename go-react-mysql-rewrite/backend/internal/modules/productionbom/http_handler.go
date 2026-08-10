package productionbom

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(s Store) Handler { return Handler{s} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /production/api/bom/", h.list)
	m.HandleFunc("POST /production/api/bom/", h.create)
	m.HandleFunc("PUT /production/api/bom/{id}/", h.update)
	m.HandleFunc("DELETE /production/api/bom/{id}/", h.delete)
	m.HandleFunc("POST /production/api/bom/{id}/copy/", h.copy)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.List(r.Context())
	if e != nil {
		out(w, 1, "获取BOM失败", []BOM{})
		return
	}
	out(w, 0, "success", v)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	v, ok := input(r)
	if !ok {
		out(w, 1, "BOM参数错误", nil)
		return
	}
	id, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, 1, "创建BOM失败", nil)
		return
	}
	out(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, ok := id(r)
	v, valid := input(r)
	if !ok || !valid || h.store.Update(r.Context(), id, v) != nil {
		out(w, 1, "更新BOM失败", nil)
		return
	}
	out(w, 0, "更新成功", nil)
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	v, ok := id(r)
	if !ok || h.store.Delete(r.Context(), v) != nil {
		out(w, 1, "删除BOM失败", nil)
		return
	}
	out(w, 0, "删除成功", nil)
}
func (h Handler) copy(w http.ResponseWriter, r *http.Request) {
	v, ok := id(r)
	if !ok {
		out(w, 1, "复制BOM失败", nil)
		return
	}
	newID, err := h.store.Copy(r.Context(), v)
	if err != nil {
		out(w, 1, "复制BOM失败", nil)
		return
	}
	out(w, 0, "BOM复制成功", map[string]int64{"id": newID})
}
func input(r *http.Request) (Input, bool) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return Input{}, false
	}
	v.Name = strings.TrimSpace(v.Name)
	v.Code = strings.TrimSpace(v.Code)
	if v.Name == "" || v.Code == "" || v.Status < 0 || v.Status > 1 {
		return Input{}, false
	}
	for i := range v.Items {
		x := &v.Items[i]
		x.MaterialName = strings.TrimSpace(x.MaterialName)
		x.MaterialCode = strings.TrimSpace(x.MaterialCode)
		x.Unit = strings.TrimSpace(x.Unit)
		if x.MaterialName == "" || x.MaterialCode == "" || x.Unit == "" || x.Quantity <= 0 || x.UnitCost < 0 {
			return Input{}, false
		}
	}
	return v, true
}
func id(r *http.Request) (int64, bool) {
	v, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return v, e == nil && v > 0
}
func out(w http.ResponseWriter, c int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": c, "msg": msg, "data": data})
}
