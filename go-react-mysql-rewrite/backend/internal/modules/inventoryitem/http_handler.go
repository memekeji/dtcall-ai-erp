package inventoryitem

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(s Store) Handler { return Handler{s} }
func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /inventory/api/item/", h.list)
	m.HandleFunc("POST /inventory/api/item/", h.create)
	m.HandleFunc("GET /inventory/api/item/{id}/", h.get)
	m.HandleFunc("PUT /inventory/api/item/{id}/", h.update)
	m.HandleFunc("DELETE /inventory/api/item/{id}/", h.delete)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.List(r.Context())
	if e != nil {
		out(w, map[string]any{"code": 1, "data": []Item{}})
		return
	}
	for i := range v {
		v[i].StatusDisplay = map[int]string{1: "启用", 0: "禁用"}[v[i].Status]
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": v, "count": len(v)})
}
func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	id, ok := id(r)
	if !ok {
		out(w, map[string]any{"code": 1})
		return
	}
	v, e := h.store.Get(r.Context(), id)
	if e != nil {
		out(w, map[string]any{"code": 1})
		return
	}
	out(w, map[string]any{"code": 0, "data": v})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	v, msg := input(r)
	if msg != "" {
		out(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	x, e := h.store.Create(r.Context(), v)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "创建成功", "data": map[string]int64{"id": x.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	x, ok := id(r)
	v, msg := input(r)
	if !ok || msg != "" || h.store.Update(r.Context(), x, v) != nil {
		out(w, map[string]any{"code": 1, "msg": "更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "更新成功"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	x, ok := id(r)
	if !ok || h.store.Delete(r.Context(), x) != nil {
		out(w, map[string]any{"code": 1, "msg": "删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func input(r *http.Request) (Input, string) {
	var v Input
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return Input{}, "请求数据格式错误"
	}
	v.Name = strings.TrimSpace(v.Name)
	v.Code = strings.TrimSpace(v.Code)
	if v.Name == "" || v.Code == "" || v.Unit == "" || v.Status < 0 || v.Status > 1 {
		return Input{}, "物料参数错误"
	}
	return v, ""
}
func id(r *http.Request) (int64, bool) {
	v, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return v, e == nil && v > 0
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(v)
}
