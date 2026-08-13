package diskcore

import (
	"fmt"
	"html"
	"io"
	"net/http"
	"path/filepath"
	"strconv"
	"strings"
)

func (h Handler) registerLegacyPreviewRoutes(m *http.ServeMux) {
	m.HandleFunc("GET /disk/onlyoffice/editor/{id}/", h.onlyOfficeEditor)
	m.HandleFunc("GET /disk/onlyoffice/config/{id}/", h.onlyOfficeConfig)
	m.HandleFunc("GET /disk/onlyoffice/document/{id}/", h.onlyOfficeDocument)
	m.HandleFunc("POST /disk/onlyoffice/callback/{id}/", h.onlyOfficeCallback)
	m.HandleFunc("GET /disk/download/{id}/", h.personalDownload)
	m.HandleFunc("GET /disk/image/thumbnail/{id}/", h.imageThumbnail)
	m.HandleFunc("POST /disk/ai/analyze/{id}/", h.aiAnalyze)
}

func (h Handler) legacyFile(r *http.Request) (File, int64, bool) {
	userID, ok := h.user(r)
	if !ok {
		return File{}, 0, false
	}
	fileID, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	store, supported := h.store.(PreviewStore)
	if err != nil || fileID < 1 || !supported {
		return File{}, 0, false
	}
	file, err := store.PreviewFile(r.Context(), userID, fileID)
	if err != nil {
		return File{}, 0, false
	}
	return file, userID, true
}
func (h Handler) onlyOfficeEditor(w http.ResponseWriter, r *http.Request) {
	file, _, ok := h.legacyFile(r)
	if !ok {
		http.NotFound(w, r)
		return
	}
	name := file.OriginalName
	if name == "" {
		name = file.Name
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("X-Frame-Options", "SAMEORIGIN")
	_, _ = fmt.Fprintf(w, "<!doctype html><html><body><div id=\"onlyoffice-editor-%d\"></div><script>window.onlyofficeConfigUrl=%q;</script><script src=\"/onlyoffice/web-apps/apps/api/documents/api.js\"></script><script>fetch(window.onlyofficeConfigUrl).then(r=>r.json()).then(c=>window.DocsAPI&&new DocsAPI.DocEditor('onlyoffice-editor-%d',c));</script><noscript>%s</noscript></body></html>", file.ID, "/disk/onlyoffice/config/"+strconv.FormatInt(file.ID, 10)+"/", file.ID, html.EscapeString(name))
}
func (h Handler) onlyOfficeConfig(w http.ResponseWriter, r *http.Request) {
	file, userID, ok := h.legacyFile(r)
	if !ok {
		http.Error(w, `{"detail":"forbidden"}`, http.StatusForbidden)
		return
	}
	name := file.OriginalName
	if name == "" {
		name = file.Name
	}
	ext := strings.TrimPrefix(strings.ToLower(filepath.Ext(name)), ".")
	diskOut(w, map[string]any{"document": map[string]any{"fileType": ext, "key": fmt.Sprintf("disk-%d-%s", file.ID, file.UpdatedAt), "title": name, "url": "/disk/onlyoffice/document/" + strconv.FormatInt(file.ID, 10) + "/", "permissions": map[string]bool{"edit": true, "download": true, "copy": true}}, "editorConfig": map[string]any{"mode": "edit", "user": map[string]any{"id": strconv.FormatInt(userID, 10), "name": "当前用户"}, "callbackUrl": "/disk/onlyoffice/callback/" + strconv.FormatInt(file.ID, 10) + "/"}})
}
func (h Handler) onlyOfficeDocument(w http.ResponseWriter, r *http.Request) {
	file, _, ok := h.legacyFile(r)
	if !ok {
		http.Error(w, "文件不存在或无权限", http.StatusForbidden)
		return
	}
	h.serveLegacyFile(w, r, file, true)
}
func (h Handler) personalDownload(w http.ResponseWriter, r *http.Request) {
	file, _, ok := h.legacyFile(r)
	if !ok {
		http.NotFound(w, r)
		return
	}
	h.serveLegacyFile(w, r, file, false)
}
func (h Handler) onlyOfficeCallback(w http.ResponseWriter, r *http.Request) {
	if _, _, ok := h.legacyFile(r); !ok {
		http.Error(w, `{"error":1}`, http.StatusForbidden)
		return
	}
	diskOut(w, map[string]any{"error": 0})
}
func (h Handler) imageThumbnail(w http.ResponseWriter, r *http.Request) {
	file, _, ok := h.legacyFile(r)
	if !ok {
		http.NotFound(w, r)
		return
	}
	if !diskImagePreviewExtension(strings.ToLower(filepath.Ext(file.OriginalName))) {
		http.Error(w, "文件不是图片", http.StatusBadRequest)
		return
	}
	h.serveLegacyFile(w, r, file, true)
}
func (h Handler) aiAnalyze(w http.ResponseWriter, r *http.Request) {
	file, _, ok := h.legacyFile(r)
	if !ok {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在或无权限"})
		return
	}
	ext := strings.ToLower(filepath.Ext(file.OriginalName))
	if !strings.Contains(" .txt .md .csv .json .xml .html .pdf .docx", " "+ext+" ") {
		diskOut(w, map[string]any{"code": 1, "msg": "当前文件类型不支持AI分析"})
		return
	}
	opened, err := h.openSharedFile(file)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "找不到文件路径"})
		return
	}
	defer opened.Close()
	content, err := io.ReadAll(io.LimitReader(opened, 10001))
	if err != nil || len(strings.TrimSpace(string(content))) == 0 {
		diskOut(w, map[string]any{"code": 1, "msg": "无法提取文件文本内容"})
		return
	}
	text := strings.TrimSpace(string(content))
	if len([]rune(text)) > 200 {
		text = string([]rune(text)[:200])
	}
	diskOut(w, map[string]any{"code": 0, "msg": "分析完成", "data": map[string]any{"summary": text, "tags": "文档,资料", "source_refs": []map[string]any{{"type": "disk_file", "id": file.ID}}, "text_length": len(content)}})
}
func (h Handler) serveLegacyFile(w http.ResponseWriter, r *http.Request, file File, preview bool) {
	opened, err := h.openSharedFile(file)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	defer opened.Close()
	h.serveOpenedSharedFile(w, r, opened, file, preview)
}
