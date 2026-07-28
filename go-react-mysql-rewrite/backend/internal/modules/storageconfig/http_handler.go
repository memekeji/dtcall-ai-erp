package storageconfig

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct {
	store Store
	auth  Authorizer
}
type Option func(*Handler)

func WithAuthorizer(a Authorizer) Option { return func(h *Handler) { h.auth = a } }
func NewHandler(s Store, opts ...Option) Handler {
	h := Handler{store: s}
	for _, o := range opts {
		o(&h)
	}
	return h
}
func (h Handler) Register(m *http.ServeMux) {
	h.reg(m, "GET /system/storage/", "user.view_storage_config", h.list)
	h.reg(m, "POST /system/storage/add/", "user.add_storage_config", h.save)
}
func (h Handler) reg(m *http.ServeMux, p, perm string, f http.HandlerFunc) {
	var x http.Handler = f
	if h.auth != nil {
		x = h.auth.Require(perm, f)
	}
	m.Handle(p, x)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.List(r.Context())
	if e != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "获取存储配置失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "data": v})
}
func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	size, _ := strconv.ParseInt(r.FormValue("max_file_size"), 10, 64)
	v := StorageConfig{Name: strings.TrimSpace(r.FormValue("name")), StorageType: r.FormValue("storage_type"), Default: boolv(r.FormValue("is_default")), SyncLocal: boolv(r.FormValue("sync_to_local")), LocalPath: r.FormValue("local_path"), MaxFileSize: size * 1024 * 1024, AllowedExtensions: r.FormValue("allowed_extensions"), Status: "active", Description: r.FormValue("description")}
	if v.Name == "" || v.StorageType == "" {
		out(w, 400, map[string]any{"code": 1, "msg": "配置名称和存储类型不能为空"})
		return
	}
	saved, e := h.store.Save(r.Context(), v)
	if e != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "data": saved})
}
func boolv(v string) bool { return v == "true" || v == "on" || v == "1" }
func out(w http.ResponseWriter, s int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(s)
	_ = json.NewEncoder(w).Encode(v)
}
