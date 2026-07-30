package meetingminutes

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type PreviewConfig struct {
	Enabled                 bool
	PublicPath, TokenSecret string
}

func (h Handler) previewConfig(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	id, err := strconv.ParseInt(rawID, 10, 64)
	if !ok || err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "会议纪要不存在"})
		return
	}
	if !h.preview.Enabled {
		http.Error(w, `{"detail":"ONLYOFFICE is disabled"}`, http.StatusServiceUnavailable)
		return
	}
	item, err := h.store.Detail(r.Context(), user, id)
	if err != nil {
		http.Error(w, `{"detail":"forbidden"}`, http.StatusForbidden)
		return
	}
	token := h.signPreviewToken(id)
	config := map[string]any{"documentType": "word", "type": "desktop", "document": map[string]any{"title": item.Title + "_会议纪要.docx", "url": h.documentURL(r, id, token), "fileType": "docx", "key": documentKey(item), "permissions": map[string]bool{"edit": false, "download": true, "print": true, "copy": true}}, "editorConfig": map[string]any{"mode": "view", "user": map[string]string{"id": strconv.FormatInt(user, 10), "name": item.RecorderName}, "customization": map[string]bool{"autosave": false, "forcesave": false}}}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(config)
}
func (h Handler) previewDocument(w http.ResponseWriter, r *http.Request, rawID string) {
	id, err := strconv.ParseInt(rawID, 10, 64)
	if err != nil || id < 1 || !h.verifyPreviewToken(id, r.URL.Query().Get("token")) {
		http.Error(w, `{"code":1,"msg":"访问令牌无效"}`, http.StatusForbidden)
		return
	}
	item, err := h.store.Document(r.Context(), id)
	if err != nil {
		http.Error(w, `{"code":1,"msg":"会议纪要不存在"}`, http.StatusNotFound)
		return
	}
	document, err := buildDOCX(item)
	if err != nil {
		http.Error(w, `{"code":1,"msg":"文档生成失败"}`, http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
	_, _ = w.Write(document)
}
func (h Handler) previewPage(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	id, err := strconv.ParseInt(rawID, 10, 64)
	if !ok || err != nil || id < 1 {
		http.NotFound(w, r)
		return
	}
	if _, err := h.store.Detail(r.Context(), user, id); err != nil {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	if !h.preview.Enabled {
		_, _ = w.Write([]byte("<!doctype html><title>ONLYOFFICE</title><p>ONLYOFFICE 未启用，请联系管理员完成文档服务配置。</p>"))
		return
	}
	apiURL := strings.TrimRight(h.preview.PublicPath, "/") + "/web-apps/apps/api/documents/api.js"
	_, _ = fmt.Fprintf(w, `<!doctype html><html><body style="margin:0"><div id="minutes-editor" style="height:100vh">正在加载文档编辑器...</div><script src="%s"></script><script>fetch('/personal/minutes/preview/config/%d/',{credentials:'include'}).then(r=>r.json()).then(c=>new DocsAPI.DocEditor('minutes-editor',c));</script></body></html>`, apiURL, id)
}
func (h Handler) signPreviewToken(id int64) string {
	expires := time.Now().Add(time.Hour).Unix()
	body := fmt.Sprintf("%d:%d", id, expires)
	mac := hmac.New(sha256.New, []byte(h.preview.TokenSecret))
	_, _ = mac.Write([]byte(body))
	return base64.RawURLEncoding.EncodeToString([]byte(body + ":" + fmt.Sprintf("%x", mac.Sum(nil))))
}
func (h Handler) verifyPreviewToken(id int64, token string) bool {
	raw, err := base64.RawURLEncoding.DecodeString(token)
	if err != nil {
		return false
	}
	parts := strings.Split(string(raw), ":")
	if len(parts) != 3 || parts[0] != strconv.FormatInt(id, 10) {
		return false
	}
	expiry, err := strconv.ParseInt(parts[1], 10, 64)
	if err != nil || expiry < time.Now().Unix() {
		return false
	}
	body := parts[0] + ":" + parts[1]
	mac := hmac.New(sha256.New, []byte(h.preview.TokenSecret))
	_, _ = mac.Write([]byte(body))
	return hmac.Equal([]byte(parts[2]), []byte(fmt.Sprintf("%x", mac.Sum(nil))))
}
func (h Handler) documentURL(r *http.Request, id int64, token string) string {
	scheme := r.Header.Get("X-Forwarded-Proto")
	if scheme == "" {
		scheme = "http"
	}
	return fmt.Sprintf("%s://%s/personal/minutes/preview/document/%d/?token=%s", scheme, r.Host, id, token)
}
func documentKey(item Minute) string {
	sum := sha256.Sum256([]byte(fmt.Sprintf("%d:%s:%s", item.ID, item.Title, item.MeetingDate)))
	return fmt.Sprintf("%x", sum[:])
}
