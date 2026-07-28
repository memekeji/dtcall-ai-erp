package storageconfig

import (
	"encoding/json"
	"errors"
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
	h.reg(m, "POST /system/storage/test/", "user.add_storage_config", h.testForm)
	m.HandleFunc("POST /system/storage/{rest...}", h.action)
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	p := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(p) < 1 || len(p) > 2 {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", p[0])
	if _, ok := h.id(r); !ok {
		http.NotFound(w, r)
		return
	}
	if len(p) == 1 {
		if h.auth != nil {
			h.auth.Require("user.change_storage_config", http.HandlerFunc(h.save)).ServeHTTP(w, r)
			return
		}
		h.save(w, r)
		return
	}
	var f http.HandlerFunc
	perm := "user.change_storage_config"
	switch p[1] {
	case "set_default":
		f = h.setDefault
	case "toggle_status":
		f = h.setStatus
	case "delete":
		f = h.delete
		perm = "user.delete_storage_config"
	case "test":
		f = h.testSaved
	default:
		http.NotFound(w, r)
		return
	}
	if h.auth != nil {
		h.auth.Require(perm, f).ServeHTTP(w, r)
		return
	}
	f(w, r)
}
func (h Handler) id(r *http.Request) (int64, bool) {
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, e == nil && id > 0
}
func (h Handler) setDefault(w http.ResponseWriter, r *http.Request) {
	id, ok := h.id(r)
	if !ok || h.store.SetDefault(r.Context(), id) != nil {
		out(w, 404, map[string]any{"code": 1, "msg": "配置不存在"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "msg": "已设置为默认存储"})
}
func (h Handler) setStatus(w http.ResponseWriter, r *http.Request) {
	id, ok := h.id(r)
	_ = r.ParseForm()
	status := r.FormValue("status")
	if !ok || (status != "active" && status != "inactive") || h.store.SetStatus(r.Context(), id, status) != nil {
		out(w, 400, map[string]any{"code": 1, "msg": "无效的状态或配置"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "msg": "状态更新成功"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, ok := h.id(r)
	if !ok || h.store.Delete(r.Context(), id) != nil {
		out(w, 404, map[string]any{"code": 1, "msg": "配置不存在"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "msg": "删除成功"})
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
	v := storageConfigFromRequest(r)
	if id, ok := h.id(r); ok {
		v.ID = id
	}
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
func (h Handler) testForm(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	message, err := validateStorageConfig(storageConfigFromRequest(r))
	if err != nil {
		out(w, http.StatusBadRequest, map[string]string{"status": "error", "message": err.Error()})
		return
	}
	out(w, http.StatusOK, map[string]string{"status": "success", "message": message})
}
func (h Handler) testSaved(w http.ResponseWriter, r *http.Request) {
	id, ok := h.id(r)
	store, supportsTests := h.store.(TestResultStore)
	if !ok || !supportsTests {
		out(w, http.StatusNotFound, map[string]string{"status": "error", "message": "配置不存在"})
		return
	}
	config, err := store.Get(r.Context(), id)
	if err != nil {
		out(w, http.StatusNotFound, map[string]string{"status": "error", "message": "配置不存在"})
		return
	}
	message, err := validateStorageConfig(config)
	if err != nil {
		_ = store.RecordTest(r.Context(), id, "error", err.Error())
		out(w, http.StatusBadRequest, map[string]string{"status": "error", "message": err.Error()})
		return
	}
	if err = store.RecordTest(r.Context(), id, "active", ""); err != nil {
		out(w, http.StatusInternalServerError, map[string]string{"status": "error", "message": "保存测试结果失败"})
		return
	}
	out(w, http.StatusOK, map[string]string{"status": "success", "message": message})
}
func storageConfigFromRequest(r *http.Request) StorageConfig {
	size, _ := strconv.ParseInt(r.FormValue("max_file_size"), 10, 64)
	nasPort, _ := strconv.Atoi(r.FormValue("nas_port"))
	return StorageConfig{
		Name: strings.TrimSpace(r.FormValue("name")), StorageType: r.FormValue("storage_type"), Default: boolv(r.FormValue("is_default")), SyncLocal: boolv(r.FormValue("sync_to_local")),
		AccessKey: r.FormValue("access_key"), SecretKey: r.FormValue("secret_key"), BucketName: r.FormValue("bucket_name"), Endpoint: r.FormValue("endpoint"), Region: r.FormValue("region"), Domain: r.FormValue("domain"), BasePath: r.FormValue("base_path"),
		NASHost: r.FormValue("nas_host"), NASPort: nasPort, NASSharePath: r.FormValue("nas_share_path"), WebDAVURL: r.FormValue("webdav_url"), WebDAVUsername: r.FormValue("webdav_username"), WebDAVPassword: r.FormValue("webdav_password"),
		LocalPath: r.FormValue("local_path"), MaxFileSize: size * 1024 * 1024, AllowedExtensions: r.FormValue("allowed_extensions"), Status: "active", Description: r.FormValue("description"),
	}
}
func validateStorageConfig(v StorageConfig) (string, error) {
	switch v.StorageType {
	case "local":
		return "本地存储无需测试连接", nil
	case "aliyun", "tencent", "huawei", "baidu", "qiniu", "aws":
		if v.AccessKey == "" || v.SecretKey == "" || v.BucketName == "" {
			return "", errors.New("请填写完整的云存储配置信息")
		}
		return "云存储配置已通过完整性校验", nil
	case "feiniu_nas", "qunhui_nas":
		if v.NASHost == "" || v.NASSharePath == "" {
			return "", errors.New("请填写完整的NAS配置信息")
		}
		return "NAS配置已通过完整性校验", nil
	case "webdav":
		if v.WebDAVURL == "" {
			return "", errors.New("请填写WebDAV地址")
		}
		return "WebDAV配置已通过完整性校验", nil
	case "":
		return "", errors.New("请选择存储类型")
	default:
		return "", errors.New("不支持的存储类型: " + v.StorageType)
	}
}
func boolv(v string) bool { return v == "true" || v == "on" || v == "1" }
func out(w http.ResponseWriter, s int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(s)
	_ = json.NewEncoder(w).Encode(v)
}
