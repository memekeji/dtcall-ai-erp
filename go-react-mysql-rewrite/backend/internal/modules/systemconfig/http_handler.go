package systemconfig

import (
	"bytes"
	"crypto/rand"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
type Handler struct {
	store      Store
	authorizer Authorizer
	mediaRoot  string
	mediaURL   string
}
type Option func(*Handler)

func WithAuthorizer(a Authorizer) Option { return func(h *Handler) { h.authorizer = a } }
func WithMedia(root, url string) Option {
	return func(h *Handler) { h.mediaRoot, h.mediaURL = root, url }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, o := range options {
		o(&h)
	}
	return h
}
func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /system/config/", "user.view_config", h.list)
	h.handle(mux, "POST /system/config/add/", "user.add_config", h.save)
	h.handle(mux, "POST /system/config/update/", "user.change_config", h.updateValue)
	h.handle(mux, "POST /system/config/toggle/", "user.change_config", h.toggle)
	h.handle(mux, "POST /system/config/upload-logo/", "user.change_config", h.uploadLogo)
	mux.HandleFunc("POST /system/config/{rest...}", h.edit)
}
func (h Handler) uploadLogo(w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, 2<<20+64<<10)
	if err := r.ParseMultipartForm(2 << 20); err != nil {
		out(w, 400, map[string]any{"code": 1, "msg": "图片大小不能超过2MB"})
		return
	}
	file, header, err := r.FormFile("logo")
	if err != nil {
		file, header, err = r.FormFile("file")
	}
	if err != nil {
		out(w, 400, map[string]any{"code": 1, "msg": "请选择要上传的图片"})
		return
	}
	defer file.Close()
	if header.Size > 2<<20 {
		out(w, 400, map[string]any{"code": 1, "msg": "图片大小不能超过2MB"})
		return
	}
	ext := strings.ToLower(filepath.Ext(header.Filename))
	allowedExt := map[string]bool{".jpg": true, ".jpeg": true, ".png": true, ".gif": true, ".ico": true, ".svg": true}
	if !allowedExt[ext] {
		out(w, 400, map[string]any{"code": 1, "msg": "不支持的图片格式，仅支持 JPG、PNG、GIF、ICO、SVG"})
		return
	}
	buffer := make([]byte, 512)
	n, _ := io.ReadFull(file, buffer)
	buffer = buffer[:n]
	contentType := http.DetectContentType(buffer)
	if ext == ".svg" && bytes.Contains(bytes.ToLower(buffer), []byte("<svg")) {
		contentType = "image/svg+xml"
	}
	allowedType := map[string]bool{"image/jpeg": true, "image/png": true, "image/gif": true, "image/x-icon": true, "image/vnd.microsoft.icon": true, "image/svg+xml": true}
	if !allowedType[contentType] {
		out(w, 400, map[string]any{"code": 1, "msg": "不支持的图片格式，仅支持 JPG、PNG、GIF、ICO、SVG"})
		return
	}
	dir := filepath.Join(h.mediaRoot, "system", "logo")
	if err = os.MkdirAll(dir, 0755); err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	var token [4]byte
	if _, err = rand.Read(token[:]); err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	name := fmt.Sprintf("logo_%x%s", token, ext)
	temp, err := os.CreateTemp(dir, ".logo-*")
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	tempName := temp.Name()
	defer os.Remove(tempName)
	_, err = temp.Write(buffer)
	tooLarge := false
	if err == nil {
		var copied int64
		copied, err = io.CopyN(temp, file, (2<<20)-int64(len(buffer))+1)
		tooLarge = err == nil && copied > (2<<20)-int64(len(buffer))
	}
	if err == nil {
		err = temp.Sync()
	}
	closeErr := temp.Close()
	if err == nil {
		err = closeErr
	}
	if err == nil {
		err = os.Rename(tempName, filepath.Join(dir, name))
	}
	if tooLarge || (err != nil && err != io.EOF) {
		out(w, 400, map[string]any{"code": 1, "msg": "图片大小不能超过2MB"})
		return
	}
	url := strings.TrimRight(h.mediaURL, "/") + "/system/logo/" + name
	if _, err = h.store.UpdateValue(r.Context(), "system_logo", url); err != nil {
		_ = os.Remove(filepath.Join(dir, name))
		out(w, 500, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "msg": "Logo上传成功", "url": url})
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, next)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "获取配置失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "data": items})
}
func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	if err := r.ParseForm(); err != nil {
		out(w, 400, map[string]any{"code": 1, "msg": "请求参数错误"})
		return
	}
	input := Input{Key: strings.TrimSpace(r.FormValue("key")), Value: r.FormValue("value"), Description: r.FormValue("description"), Active: parseBool(r.FormValue("is_active"), true)}
	if id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64); id > 0 {
		input.ID = id
	}
	if input.Key == "" {
		out(w, 400, map[string]any{"code": 1, "msg": "配置键不能为空"})
		return
	}
	c, err := h.store.Save(r.Context(), input)
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "更新失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "msg": "更新成功", "data": c})
}
func (h Handler) edit(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) != 2 || parts[1] != "edit" {
		http.NotFound(w, r)
		return
	}
	if _, err := strconv.ParseInt(parts[0], 10, 64); err != nil {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", parts[0])
	if h.authorizer != nil {
		h.authorizer.Require("user.change_config", http.HandlerFunc(h.save)).ServeHTTP(w, r)
		return
	}
	h.save(w, r)
}
func (h Handler) updateValue(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	key := strings.TrimSpace(r.FormValue("key"))
	if key == "" {
		out(w, 400, map[string]any{"code": 1, "msg": "配置键不能为空"})
		return
	}
	c, err := h.store.UpdateValue(r.Context(), key, r.FormValue("value"))
	writeResult(w, c, err, "更新成功")
}
func (h Handler) toggle(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	key := strings.TrimSpace(r.FormValue("key"))
	if key == "" {
		out(w, 400, map[string]any{"code": 1, "msg": "配置键不能为空"})
		return
	}
	c, err := h.store.SetActive(r.Context(), key, parseBool(r.FormValue("is_active"), true))
	writeResult(w, c, err, "状态更新成功")
}
func writeResult(w http.ResponseWriter, c Config, err error, message string) {
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "更新失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "msg": message, "data": c})
}
func parseBool(value string, fallback bool) bool {
	if value == "" {
		return fallback
	}
	parsed, err := strconv.ParseBool(value)
	return err == nil && parsed
}
func out(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
