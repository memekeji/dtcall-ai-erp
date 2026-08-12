package serviceconfig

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

func WithAuthorizer(auth Authorizer) Option { return func(h *Handler) { h.auth = auth } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}

func (h Handler) Register(mux *http.ServeMux) {
	h.registerRoutes(mux, "/system/config/service/")
	h.registerRoutes(mux, "/system/service-config/")
}
func (h Handler) registerRoutes(mux *http.ServeMux, base string) {
	h.reg(mux, "GET "+base, "user.view_service_config", h.list)
	h.reg(mux, "GET "+base+"providers/", "user.view_service_config", h.providers)
	h.reg(mux, "POST "+base+"add/", "user.add_service_config", h.save)
	h.reg(mux, "POST "+base+"toggle/", "user.change_service_config", h.toggle)
	h.reg(mux, "POST "+base+"test/", "user.change_service_config", h.testForm)
	h.reg(mux, "GET "+base+"{id}/", "user.view_service_config", h.detail)
	mux.HandleFunc("POST "+base+"{rest...}", h.action)
}
func (h Handler) reg(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.auth != nil {
		handler = h.auth.Require(permission, next)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 0 || parts[0] == "" {
		http.NotFound(w, r)
		return
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	if err != nil || id < 1 {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", parts[0])
	if len(parts) == 1 || (len(parts) == 2 && parts[1] == "edit") {
		h.authorized("user.change_service_config", h.save).ServeHTTP(w, r)
		return
	}
	if len(parts) != 2 {
		http.NotFound(w, r)
		return
	}
	switch parts[1] {
	case "delete":
		h.authorized("user.delete_service_config", h.delete).ServeHTTP(w, r)
	case "test":
		h.authorized("user.change_service_config", h.testSaved).ServeHTTP(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) authorized(permission string, next http.HandlerFunc) http.Handler {
	if h.auth != nil {
		return h.auth.Require(permission, next)
	}
	return next
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		write(w, 500, map[string]any{"code": 1, "msg": "获取服务配置失败"})
		return
	}
	write(w, 200, map[string]any{"code": 0, "data": items})
}
func (h Handler) providers(w http.ResponseWriter, r *http.Request) {
	write(w, 200, map[string]any{"providers": Providers(r.URL.Query().Get("category"))})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	config, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		write(w, 404, map[string]any{"code": 1, "msg": "配置不存在"})
		return
	}
	write(w, 200, map[string]any{"code": 0, "data": config})
}
func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	config := configFromRequest(r)
	config.ID = requestID(r)
	if config.Name == "" || config.Category == "" || config.Provider == "" {
		write(w, 400, map[string]any{"code": 1, "msg": "配置名称、服务类别和服务商不能为空"})
		return
	}
	if _, exists := providerOptions[config.Category]; !exists {
		write(w, 400, map[string]any{"code": 1, "msg": "不支持的服务类型"})
		return
	}
	config.Status = statusFor(config.Enabled)
	saved, err := h.store.Save(r.Context(), config)
	if err != nil {
		write(w, 500, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	write(w, 200, map[string]any{"code": 0, "msg": "服务配置保存成功", "data": saved})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	if err := h.store.Delete(r.Context(), requestID(r)); err != nil {
		write(w, 404, map[string]any{"code": 1, "msg": "配置不存在"})
		return
	}
	write(w, 200, map[string]any{"code": 0, "msg": "服务配置删除成功！", "success": true})
}
func (h Handler) toggle(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	id, err := strconv.ParseInt(r.FormValue("pk"), 10, 64)
	if err != nil || id < 1 {
		write(w, 400, map[string]any{"code": 1, "msg": "配置ID不能为空"})
		return
	}
	saved, err := h.store.SetEnabled(r.Context(), id, parseBool(r.FormValue("is_enabled")))
	if err != nil {
		write(w, 404, map[string]any{"code": 1, "msg": "配置不存在"})
		return
	}
	write(w, 200, map[string]any{"code": 0, "msg": "状态更新成功", "data": saved})
}
func (h Handler) testForm(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	config := configFromRequest(r)
	status, message := validateService(config)
	code := http.StatusOK
	if status == "error" {
		code = http.StatusBadRequest
	}
	write(w, code, map[string]string{"status": status, "message": message})
}
func (h Handler) testSaved(w http.ResponseWriter, r *http.Request) {
	config, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		write(w, 404, map[string]string{"status": "error", "message": "配置不存在"})
		return
	}
	status, message := validateService(config)
	lastError := ""
	if status == "error" {
		lastError = message
	}
	if _, err = h.store.RecordTest(r.Context(), config.ID, map[string]string{"success": "active", "error": "error"}[status], lastError); err != nil {
		write(w, 500, map[string]string{"status": "error", "message": "保存测试结果失败"})
		return
	}
	code := http.StatusOK
	if status == "error" {
		code = http.StatusBadRequest
	}
	write(w, code, map[string]string{"status": status, "message": message})
}
func configFromRequest(r *http.Request) ServiceConfig {
	rate, _ := strconv.Atoi(r.FormValue("request_rate_limit"))
	size, _ := strconv.ParseInt(r.FormValue("max_audio_size"), 10, 64)
	return ServiceConfig{Name: strings.TrimSpace(r.FormValue("name")), Category: r.FormValue("category"), Provider: r.FormValue("provider"), APIKey: r.FormValue("api_key"), APISecret: r.FormValue("api_secret"), BaseURL: r.FormValue("base_url"), TemplateID: r.FormValue("template_id"), SignName: r.FormValue("sign_name"), RequestRateLimit: rate, MaxAudioSize: size, SupportedFormats: r.FormValue("supported_formats"), ExtraConfig: r.FormValue("extra_config"), Enabled: parseBool(r.FormValue("is_enabled")), Description: r.FormValue("description")}
}
func requestID(r *http.Request) int64 {
	id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id
}
func parseBool(value string) bool { return value == "true" || value == "1" || value == "on" }
func validateService(config ServiceConfig) (string, string) {
	if strings.TrimSpace(config.APIKey) == "" {
		return "error", "API密钥未配置"
	}
	if config.Category == "document" && config.Provider == "onlyoffice" && strings.TrimSpace(config.BaseURL) == "" {
		return "error", "ONLYOFFICE 公共访问路径未配置"
	}
	if _, exists := providerOptions[config.Category]; !exists {
		return "error", "不支持的服务类型"
	}
	return "success", serviceSuccessMessage(config)
}
func serviceSuccessMessage(config ServiceConfig) string {
	names := map[string]string{"sms": "短信服务", "stt": "语音转文本服务", "tts": "文本转语音服务", "ocr": "OCR识别服务", "ai": "AI服务", "document": "ONLYOFFICE 文档服务"}
	return names[config.Category] + "配置正确"
}
func write(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}

var _ = errors.Is
