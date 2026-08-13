package projectcore

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

var projectUploadExtensions = map[string]bool{".doc": true, ".docx": true, ".pdf": true, ".txt": true, ".xls": true, ".xlsx": true, ".ppt": true, ".pptx": true, ".zip": true, ".rar": true}
var projectOnlyOfficeExtensions = map[string]bool{".doc": true, ".docx": true, ".xls": true, ".xlsx": true, ".ppt": true, ".pptx": true}

type projectStatsStore interface {
	ProjectStats(context.Context, int64, int64) (map[string]any, error)
}

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /api/project/comments/", "project.view_project", h.comments)
	h.handle(mux, "POST /api/project/comments/", "project.change_project", h.createComment)
	h.handle(mux, "GET /api/project/comments/by_object/", "project.view_project", h.commentsByObject)
	h.handle(mux, "GET /api/project/comments/mention_candidates/", "project.view_project", h.commentMentionCandidates)
	h.handle(mux, "GET /api/project/comments/notification_state/", "project.view_project", h.commentNotificationState)
	h.handle(mux, "PUT /api/project/comments/{id}/", "project.change_project", h.updateComment)
	h.handle(mux, "PATCH /api/project/comments/{id}/", "project.change_project", h.updateComment)
	h.handle(mux, "DELETE /api/project/comments/{id}/", "project.change_project", h.deleteComment)
	h.handle(mux, "GET /project/", "project.view_project", h.read)
	h.handle(mux, "GET /project/detail/{id}/", "project.view_project", h.detail)
	h.handle(mux, "GET /project/ai/progress-analysis/", "project.view_project", h.riskWorkbench)
	h.handle(mux, "GET /project/ai/progress-analysis/{id}/", "project.view_project", h.riskWorkbench)
	h.handle(mux, "GET /project/ai/risk-prediction/", "project.view_project", h.riskWorkbench)
	h.handle(mux, "GET /project/ai/risk-prediction/{id}/", "project.view_project", h.riskWorkbench)
	h.handle(mux, "GET /project/api/{path...}", "project.view_project", h.apiGet)
	h.handle(mux, "POST /project/api/{path...}", "project.change_project", h.apiPost)
	h.handle(mux, "PUT /project/api/{path...}", "project.change_project", h.apiPut)
	h.handle(mux, "DELETE /project/api/{path...}", "project.change_project", h.apiDelete)
	h.handle(mux, "POST /project/document/upload/", "project.change_project", h.uploadDocument)
	h.handle(mux, "GET /project/document/", "project.view_project", h.legacyDocumentList)
	h.handle(mux, "GET /project/document/datalist/", "project.view_project", h.legacyDocumentList)
	h.handle(mux, "GET /project/document/add/", "project.change_project", h.legacyDocumentAddForm)
	h.handle(mux, "POST /project/document/add/", "project.change_project", h.legacyCreateDocument)
	h.handle(mux, "GET /project/document/edit/{id}/", "project.change_project", h.legacyDocumentDetail)
	h.handle(mux, "POST /project/document/edit/{id}/", "project.change_project", h.legacyUpdateDocument)
	h.handle(mux, "POST /project/document/delete/{id}/", "project.change_project", h.legacyDeleteDocument)
	h.handle(mux, "GET /project/document/detail/{id}/", "project.view_project", h.legacyDocumentDetail)
	h.handle(mux, "POST /adm/project/document/add/", "project.change_project", h.legacyCreateDocument)
	h.handle(mux, "GET /adm/project/document/", "project.view_project", h.legacyDocumentList)
	h.handle(mux, "GET /adm/project/document/datalist/", "project.view_project", h.legacyDocumentList)
	h.handle(mux, "GET /adm/project/document/add/", "project.change_project", h.legacyDocumentAddForm)
	h.handle(mux, "GET /adm/project/document/edit/{id}/", "project.change_project", h.legacyDocumentDetail)
	h.handle(mux, "POST /adm/project/document/edit/{id}/", "project.change_project", h.legacyUpdateDocument)
	h.handle(mux, "POST /adm/project/document/delete/{id}/", "project.change_project", h.legacyDeleteDocument)
	h.handle(mux, "GET /adm/project/document/detail/{id}/", "project.view_project", h.legacyDocumentDetail)
	h.handle(mux, "POST /adm/project/document/upload/", "project.change_project", h.uploadDocument)
	h.handle(mux, "GET /project/document/onlyoffice/config/{id}/", "project.view_project", h.onlyOfficeConfig)
	h.handle(mux, "GET /project/document/onlyoffice/{id}/", "project.view_project", h.onlyOfficeEditor)
	mux.HandleFunc("GET /project/document/onlyoffice/temp/config/", h.onlyOfficeTempConfig)
	mux.HandleFunc("GET /project/document/onlyoffice/file/", h.onlyOfficeFile)
	mux.HandleFunc("POST /project/document/onlyoffice/callback/{id}/", h.onlyOfficeCallback)
	mux.HandleFunc("POST /project/", h.mutate)
}

func (h Handler) comments(w http.ResponseWriter, r *http.Request) {
	contentType, objectID, message := commentObjectParams(r)
	if message != "" {
		http.Error(w, message, http.StatusBadRequest)
		return
	}
	h.listComments(w, r, contentType, objectID)
}

func (h Handler) commentsByObject(w http.ResponseWriter, r *http.Request) {
	contentType, objectID, message := commentObjectParams(r)
	if message != "" {
		http.Error(w, message, http.StatusBadRequest)
		return
	}
	h.listComments(w, r, contentType, objectID)
}

func (h Handler) listComments(w http.ResponseWriter, r *http.Request, contentType string, objectID int64) {
	userID, ok := h.user(r)
	if !ok {
		http.Error(w, "Authentication credentials were not provided.", http.StatusUnauthorized)
		return
	}
	store, supported := h.store.(commentStore)
	if !supported {
		http.Error(w, "评论服务不可用", http.StatusServiceUnavailable)
		return
	}
	comments, err := store.ListComments(r.Context(), userID, objectID, contentType)
	if err != nil {
		commentError(w, err)
		return
	}
	if comments == nil {
		comments = []Comment{}
	}
	out(w, comments)
}

func (h Handler) createComment(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		http.Error(w, "Authentication credentials were not provided.", http.StatusUnauthorized)
		return
	}
	var input CommentInput
	if err := json.NewDecoder(r.Body).Decode(&input); err != nil {
		http.Error(w, "Invalid comment payload", http.StatusBadRequest)
		return
	}
	input.ContentType = normalizeCommentContentType(input.ContentType, input.ContentTypeID)
	input.Content = strings.TrimSpace(input.Content)
	if input.ContentType == "" || input.ObjectID < 1 || input.Content == "" {
		http.Error(w, "Missing required parameters: content_type_id, object_id and content", http.StatusBadRequest)
		return
	}
	store, supported := h.store.(commentStore)
	if !supported {
		http.Error(w, "评论服务不可用", http.StatusServiceUnavailable)
		return
	}
	comment, err := store.CreateComment(r.Context(), userID, input)
	if err != nil {
		commentError(w, err)
		return
	}
	w.WriteHeader(http.StatusCreated)
	out(w, comment)
}

func (h Handler) updateComment(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok {
		http.Error(w, "Authentication credentials were not provided.", http.StatusUnauthorized)
		return
	}
	if err != nil || id < 1 {
		http.Error(w, "Invalid comment id", http.StatusBadRequest)
		return
	}
	var input struct {
		Content string `json:"content"`
	}
	if json.NewDecoder(r.Body).Decode(&input) != nil || strings.TrimSpace(input.Content) == "" {
		http.Error(w, "Comment content is required", http.StatusBadRequest)
		return
	}
	store, supported := h.store.(commentStore)
	if !supported {
		http.Error(w, "评论服务不可用", http.StatusServiceUnavailable)
		return
	}
	comment, err := store.UpdateComment(r.Context(), userID, id, strings.TrimSpace(input.Content))
	if err != nil {
		commentError(w, err)
		return
	}
	out(w, comment)
}

func (h Handler) deleteComment(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok {
		http.Error(w, "Authentication credentials were not provided.", http.StatusUnauthorized)
		return
	}
	if err != nil || id < 1 {
		http.Error(w, "Invalid comment id", http.StatusBadRequest)
		return
	}
	store, supported := h.store.(commentStore)
	if !supported {
		http.Error(w, "评论服务不可用", http.StatusServiceUnavailable)
		return
	}
	if err := store.DeleteComment(r.Context(), userID, id); err != nil {
		commentError(w, err)
		return
	}
	out(w, map[string]string{"message": "评论已删除"})
}

func (h Handler) commentMentionCandidates(w http.ResponseWriter, r *http.Request) {
	contentType, projectID, message := commentObjectParams(r)
	if message != "" {
		http.Error(w, message, http.StatusBadRequest)
		return
	}
	if contentType != "project" {
		http.Error(w, "Mention candidates only support project comments", http.StatusBadRequest)
		return
	}
	userID, ok := h.user(r)
	if !ok {
		http.Error(w, "Authentication credentials were not provided.", http.StatusUnauthorized)
		return
	}
	store, supported := h.store.(commentStore)
	if !supported {
		http.Error(w, "评论服务不可用", http.StatusServiceUnavailable)
		return
	}
	members, err := store.CommentMentionCandidates(r.Context(), userID, projectID)
	if err != nil {
		commentError(w, err)
		return
	}
	results := make([]map[string]any, 0, len(members))
	for _, member := range members {
		displayName := member.Name
		if displayName == "" {
			displayName = member.Username
		}
		results = append(results, map[string]any{"id": member.ID, "username": member.Username, "name": member.Name, "display_name": displayName})
	}
	out(w, map[string]any{"results": results})
}

func (h Handler) commentNotificationState(w http.ResponseWriter, r *http.Request) {
	projectID, err := strconv.ParseInt(r.URL.Query().Get("object_id"), 10, 64)
	if err != nil || projectID < 1 {
		http.Error(w, "Missing required parameter: object_id", http.StatusBadRequest)
		return
	}
	userID, ok := h.user(r)
	if !ok {
		http.Error(w, "Authentication credentials were not provided.", http.StatusUnauthorized)
		return
	}
	store, supported := h.store.(commentStore)
	if !supported {
		http.Error(w, "评论服务不可用", http.StatusServiceUnavailable)
		return
	}
	state, err := store.CommentNotificationState(r.Context(), userID, projectID)
	if err != nil {
		commentError(w, err)
		return
	}
	out(w, state)
}

func commentObjectParams(r *http.Request) (string, int64, string) {
	contentType := normalizeCommentContentType(r.URL.Query().Get("content_type"), 0)
	objectID, err := strconv.ParseInt(r.URL.Query().Get("object_id"), 10, 64)
	if contentType == "" || err != nil || objectID < 1 {
		return "", 0, "Missing required parameters: content_type and object_id"
	}
	return contentType, objectID, ""
}

func normalizeCommentContentType(value string, contentTypeID int64) string {
	value = strings.ToLower(strings.TrimSpace(value))
	if value == "project" || (value == "" && contentTypeID > 0) {
		return "project"
	}
	return ""
}

func commentError(w http.ResponseWriter, err error) {
	switch err {
	case errCommentNotFound:
		http.Error(w, "Invalid object_id", http.StatusNotFound)
	case errCommentForbidden:
		http.Error(w, "您没有权限修改此评论", http.StatusForbidden)
	default:
		http.Error(w, "评论请求失败", http.StatusBadRequest)
	}
}
func (h Handler) onlyOfficeConfig(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "文档参数无效"})
		return
	}
	if !h.onlyOffice.Enabled {
		out(w, map[string]any{"code": 1, "msg": "ONLYOFFICE is disabled"})
		return
	}
	document, err := h.store.GetDocument(r.Context(), userID, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "文档不存在或无权访问"})
		return
	}
	ext := strings.ToLower(filepath.Ext(document.FilePath))
	if !projectOnlyOfficeExtensions[ext] {
		out(w, map[string]any{"code": 1, "msg": "不支持的文件格式"})
		return
	}
	if path, pathErr := h.safePath(document.FilePath); pathErr != nil {
		out(w, map[string]any{"code": 1, "msg": "文档不存在"})
		return
	} else if _, pathErr = os.Stat(path); pathErr != nil {
		out(w, map[string]any{"code": 1, "msg": "文档不存在"})
		return
	}
	token := h.signToken(fmt.Sprintf("doc-%d", document.ID))
	callback := h.signCallback(document.ID)
	base := requestBaseURL(r)
	fileURL := base + "/project/document/onlyoffice/file/?token=" + url.QueryEscape(token)
	callbackURL := base + "/project/document/onlyoffice/callback/" + strconv.FormatInt(document.ID, 10) + "/?token=" + url.QueryEscape(callback)
	out(w, map[string]any{"code": 0, "data": map[string]any{"document": map[string]any{"title": document.Title, "fileType": strings.TrimPrefix(ext, "."), "key": fmt.Sprintf("project-%d-%s", document.ID, document.UpdateTime), "url": fileURL}, "editorConfig": map[string]any{"mode": "edit", "user": map[string]any{"id": strconv.FormatInt(userID, 10)}}, "callbackUrl": callbackURL}})
}
func (h Handler) onlyOfficeEditor(w http.ResponseWriter, r *http.Request) {
	if !h.onlyOffice.Enabled {
		http.Error(w, "ONLYOFFICE is disabled", http.StatusServiceUnavailable)
		return
	}
	if _, err := strconv.ParseInt(r.PathValue("id"), 10, 64); err != nil {
		http.NotFound(w, r)
		return
	}
	id := r.PathValue("id")
	script := strings.TrimRight(h.onlyOffice.PublicPath, "/") + "/web-apps/apps/api/documents/api.js"
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	_, _ = fmt.Fprintf(w, `<!doctype html><html><head><meta charset="utf-8"><title>OnlyOffice</title></head><body style="margin:0"><div id="project-onlyoffice-editor" style="height:100vh">正在加载文档编辑器...</div><script src="%s"></script><script>fetch('/project/document/onlyoffice/config/%s/',{credentials:'include'}).then(function(r){return r.json()}).then(function(v){if(v.code!==0)throw new Error(v.msg||'配置加载失败');new DocsAPI.DocEditor('project-onlyoffice-editor',v.data)}).catch(function(e){document.getElementById('project-onlyoffice-editor').textContent=e.message});</script></body></html>`, script, id)
}
func (h Handler) onlyOfficeTempConfig(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		outStatus(w, http.StatusForbidden, map[string]any{"detail": "forbidden"})
		return
	}
	token := r.URL.Query().Get("token")
	raw, err := base64.RawURLEncoding.DecodeString(token)
	if err != nil {
		outStatus(w, http.StatusForbidden, map[string]any{"detail": "forbidden"})
		return
	}
	p := strings.Split(string(raw), ":")
	if len(p) != 3 || !h.verifyToken(p[0], token) || !strings.HasPrefix(p[0], "temp-") {
		outStatus(w, http.StatusForbidden, map[string]any{"detail": "forbidden"})
		return
	}
	relative, err := base64.RawURLEncoding.DecodeString(strings.TrimPrefix(p[0], "temp-"))
	if err != nil {
		outStatus(w, http.StatusForbidden, map[string]any{"detail": "forbidden"})
		return
	}
	path := string(relative)
	absolute, err := h.safePath(path)
	if err != nil {
		outStatus(w, http.StatusForbidden, map[string]any{"detail": "forbidden"})
		return
	}
	if _, err := os.Stat(absolute); err != nil {
		http.NotFound(w, r)
		return
	}
	ext := strings.ToLower(filepath.Ext(path))
	if !projectOnlyOfficeExtensions[ext] {
		outStatus(w, http.StatusBadRequest, map[string]any{"detail": "unsupported file type"})
		return
	}
	fileToken := h.signToken(p[0])
	base := requestBaseURL(r)
	out(w, map[string]any{"code": 0, "data": map[string]any{"document": map[string]any{"title": filepath.Base(path), "fileType": strings.TrimPrefix(ext, "."), "key": fmt.Sprintf("temp-%x", sha256.Sum256([]byte(path))), "url": base + "/project/document/onlyoffice/file/?token=" + url.QueryEscape(fileToken)}, "editorConfig": map[string]any{"mode": "view", "user": map[string]any{"id": "temp"}}}})
}
func (h Handler) uploadDocument(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err := r.ParseMultipartForm(50 << 20); err != nil {
		out(w, map[string]any{"code": 1, "msg": "上传数据错误"})
		return
	}
	file, header, err := r.FormFile("file")
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "请选择上传文件"})
		return
	}
	defer func() { _ = r.MultipartForm.RemoveAll() }()
	defer file.Close()
	name := strings.TrimSpace(header.Filename)
	ext := strings.ToLower(filepath.Ext(name))
	if header.Size > 50<<20 {
		out(w, map[string]any{"code": 1, "msg": "文件大小不能超过50MB"})
		return
	}
	if !projectUploadExtensions[ext] {
		out(w, map[string]any{"code": 1, "msg": "不支持的文件格式"})
		return
	}
	path := "documents/" + strconv.FormatInt(time.Now().UnixNano(), 10) + ext
	absolute, err := h.safePath(path)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	if err := os.MkdirAll(filepath.Dir(absolute), 0755); err != nil {
		out(w, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	tmp, err := os.CreateTemp(filepath.Dir(absolute), ".upload-*")
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	tmpName := tmp.Name()
	var copied int64
	if copied, err = io.Copy(tmp, io.LimitReader(file, 50<<20+1)); err == nil && copied > 50<<20 {
		err = fmt.Errorf("file too large")
	}
	if err == nil {
		err = tmp.Close()
	} else {
		_ = tmp.Close()
	}
	if err != nil {
		_ = os.Remove(tmpName)
		out(w, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	if err = os.Rename(tmpName, absolute); err != nil {
		_ = os.Remove(tmpName)
		out(w, map[string]any{"code": 1, "msg": "上传失败"})
		return
	}
	tempToken := h.signToken("temp-" + base64.RawURLEncoding.EncodeToString([]byte(path)))
	out(w, map[string]any{"code": 0, "msg": "文件上传成功", "data": map[string]any{"file_path": path, "file_url": "/uploads/" + path, "original_name": name, "file_size": header.Size, "onlyoffice_supported": projectOnlyOfficeExtensions[ext], "onlyoffice_temp_token": tempToken, "onlyoffice_temp_config_url": "/project/document/onlyoffice/temp/config/?token=" + url.QueryEscape(tempToken)}})
}

func requestBaseURL(r *http.Request) string {
	scheme := r.Header.Get("X-Forwarded-Proto")
	if scheme == "" {
		scheme = "http"
	}
	return scheme + "://" + r.Host
}
func (h Handler) signToken(value string) string {
	exp := time.Now().Add(time.Hour).Unix()
	body := fmt.Sprintf("%s:%d", value, exp)
	mac := hmac.New(sha256.New, []byte(h.onlyOffice.TokenSecret))
	_, _ = mac.Write([]byte(body))
	return base64.RawURLEncoding.EncodeToString([]byte(body + ":" + fmt.Sprintf("%x", mac.Sum(nil))))
}
func (h Handler) verifyToken(value, token string) bool {
	raw, err := base64.RawURLEncoding.DecodeString(token)
	if err != nil {
		return false
	}
	p := strings.Split(string(raw), ":")
	if len(p) != 3 || p[0] != value {
		return false
	}
	exp, err := strconv.ParseInt(p[1], 10, 64)
	if err != nil || exp < time.Now().Unix() {
		return false
	}
	mac := hmac.New(sha256.New, []byte(h.onlyOffice.TokenSecret))
	_, _ = mac.Write([]byte(p[0] + ":" + p[1]))
	return hmac.Equal([]byte(p[2]), []byte(fmt.Sprintf("%x", mac.Sum(nil))))
}
func (h Handler) signCallback(id int64) string { return h.signToken(fmt.Sprintf("callback-%d", id)) }
func (h Handler) safePath(relative string) (string, error) {
	root, err := filepath.Abs(h.mediaRoot)
	if err != nil {
		return "", err
	}
	clean := filepath.Clean(filepath.FromSlash(relative))
	if filepath.IsAbs(clean) || clean == "." || strings.HasPrefix(clean, ".."+string(filepath.Separator)) {
		return "", fmt.Errorf("invalid path")
	}
	absolute := filepath.Join(root, clean)
	if absolute != root && !strings.HasPrefix(absolute, root+string(filepath.Separator)) {
		return "", fmt.Errorf("invalid path")
	}
	return absolute, nil
}
func (h Handler) onlyOfficeFile(w http.ResponseWriter, r *http.Request) {
	token := r.URL.Query().Get("token")
	raw, err := base64.RawURLEncoding.DecodeString(token)
	if err != nil {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	p := strings.Split(string(raw), ":")
	if len(p) != 3 || !h.verifyToken(p[0], token) || (!strings.HasPrefix(p[0], "doc-") && !strings.HasPrefix(p[0], "temp-")) {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	if strings.HasPrefix(p[0], "temp-") {
		rawPath, err := base64.RawURLEncoding.DecodeString(strings.TrimPrefix(p[0], "temp-"))
		if err != nil {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		path, err := h.safePath(string(rawPath))
		if err != nil {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		http.ServeFile(w, r, path)
		return
	}
	id, _ := strconv.ParseInt(strings.TrimPrefix(p[0], "doc-"), 10, 64)
	doc, err := h.store.GetDocumentByID(r.Context(), id)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	path, err := h.safePath(doc.FilePath)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	http.ServeFile(w, r, path)
}
func (h Handler) onlyOfficeCallback(w http.ResponseWriter, r *http.Request) {
	if !h.onlyOffice.Enabled {
		outStatus(w, http.StatusServiceUnavailable, map[string]any{"error": 1})
		return
	}
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || !h.verifyToken(fmt.Sprintf("callback-%d", id), r.URL.Query().Get("token")) {
		outStatus(w, http.StatusForbidden, map[string]any{"error": 1})
		return
	}
	var body struct {
		Status int    `json:"status"`
		URL    string `json:"url"`
	}
	if json.NewDecoder(r.Body).Decode(&body) != nil {
		outStatus(w, http.StatusBadRequest, map[string]any{"error": 1})
		return
	}
	if body.Status != 2 && body.Status != 6 {
		out(w, map[string]any{"error": 0})
		return
	}
	parsed, err := url.Parse(body.URL)
	if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") {
		outStatus(w, http.StatusBadRequest, map[string]any{"error": 1})
		return
	}
	userID, _ := h.user(r)
	doc, err := h.store.GetDocument(r.Context(), userID, id)
	if err != nil {
		outStatus(w, http.StatusNotFound, map[string]any{"error": 1})
		return
	}
	target, err := h.safePath(doc.FilePath)
	if err != nil {
		outStatus(w, http.StatusBadRequest, map[string]any{"error": 1})
		return
	}
	req, _ := http.NewRequestWithContext(r.Context(), http.MethodGet, body.URL, nil)
	resp, err := http.DefaultClient.Do(req)
	if err != nil || resp.StatusCode < 200 || resp.StatusCode >= 300 {
		if resp != nil {
			resp.Body.Close()
		}
		outStatus(w, http.StatusBadGateway, map[string]any{"error": 1})
		return
	}
	defer resp.Body.Close()
	if err := os.MkdirAll(filepath.Dir(target), 0755); err != nil {
		outStatus(w, http.StatusInternalServerError, map[string]any{"error": 1})
		return
	}
	tmp, err := os.CreateTemp(filepath.Dir(target), ".callback-*")
	if err != nil {
		outStatus(w, http.StatusInternalServerError, map[string]any{"error": 1})
		return
	}
	name := tmp.Name()
	copied, copyErr := io.Copy(tmp, io.LimitReader(resp.Body, 50<<20+1))
	closeErr := tmp.Close()
	if copyErr != nil || closeErr != nil || copied > 50<<20 {
		_ = os.Remove(name)
		outStatus(w, http.StatusInternalServerError, map[string]any{"error": 1})
		return
	}
	if err := os.Rename(name, target); err != nil {
		_ = os.Remove(name)
		outStatus(w, http.StatusInternalServerError, map[string]any{"error": 1})
		return
	}
	out(w, map[string]any{"error": 0})
}
func outStatus(w http.ResponseWriter, status int, value any) { w.WriteHeader(status); out(w, value) }
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, handler)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) read(w http.ResponseWriter, r *http.Request) {
	if strings.Trim(strings.TrimPrefix(r.URL.Path, "/project/"), "/") != "datalist" {
		out(w, map[string]any{"code": 1, "msg": "项目不存在"})
		return
	}
	userID, ok := h.user(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("keywords")), Status: intQuery(r, "status"), CategoryID: idQuery(r, "category_id"), ManagerID: idQuery(r, "manager_id"), CustomerID: idQuery(r, "customer_id"), Page: positiveQuery(r, "page", 1), Limit: positiveQuery(r, "limit", 20)}
	items, count, err := h.store.List(r.Context(), userID, filter)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取项目失败", "count": 0, "data": []Project{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := detailRouteID(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if !validID {
		out(w, map[string]any{"code": 1, "msg": "项目参数错误"})
		return
	}
	item, members, err := h.store.Detail(r.Context(), userID, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目不存在或无访问权限"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"project": item, "members": members}})
}

func (h Handler) riskWorkbench(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	location := "/#projects"
	if id := r.PathValue("id"); id != "" {
		if projectID, err := strconv.ParseInt(id, 10, 64); err == nil && projectID > 0 {
			location += "?project_id=" + strconv.FormatInt(projectID, 10)
		}
	}
	http.Redirect(w, r, location, http.StatusFound)
}

func apiPathParts(r *http.Request) []string {
	path := strings.Trim(r.PathValue("path"), "/")
	if path == "" {
		return nil
	}
	return strings.Split(path, "/")
}
func (h Handler) apiGet(w http.ResponseWriter, r *http.Request) {
	parts := apiPathParts(r)
	switch {
	case len(parts) == 2 && parts[1] == "steps":
		h.listSteps(w, r)
	case len(parts) == 2 && parts[1] == "documents":
		h.listDocuments(w, r)
	case len(parts) == 3 && parts[0] == "projects" && parts[2] == "member_hours":
		h.memberHours(w, r)
	case len(parts) == 3 && parts[0] == "projects" && parts[2] == "stats":
		h.stats(w, r)
	case len(parts) == 3 && parts[0] == "ai" && parts[1] == "risk-prediction":
		h.riskPrediction(w, r)
	case len(parts) == 3 && parts[0] == "ai" && parts[1] == "progress-analysis":
		h.riskPrediction(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) stats(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	store, supported := h.store.(projectStatsStore)
	if !supported {
		out(w, map[string]any{"code": 1, "msg": "项目统计服务不可用"})
		return
	}
	result, err := store.ProjectStats(r.Context(), userID, projectID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目不存在或无访问权限"})
		return
	}
	out(w, map[string]any{"code": 0, "data": result})
}
func (h Handler) riskPrediction(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	path := strings.TrimPrefix(strings.Trim(r.URL.Path, "/"), "project/api/")
	parts := strings.Split(strings.Trim(path, "/"), "/")
	var projectID int64
	var err error
	if len(parts) == 3 && parts[0] == "ai" && (parts[1] == "risk-prediction" || parts[1] == "progress-analysis") {
		projectID, err = strconv.ParseInt(parts[2], 10, 64)
	} else {
		err = fmt.Errorf("invalid project risk path")
	}
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil || projectID < 1 {
		out(w, map[string]any{"code": 1, "msg": "项目参数无效"})
		return
	}
	result, err := h.store.PredictRisk(r.Context(), userID, projectID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目不存在或无访问权限"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": result})
}
func (h Handler) apiPost(w http.ResponseWriter, r *http.Request) {
	parts := apiPathParts(r)
	switch {
	case len(parts) == 2 && parts[1] == "steps":
		h.createStep(w, r)
	case len(parts) == 2 && parts[1] == "documents":
		h.createDocument(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) apiPut(w http.ResponseWriter, r *http.Request) {
	parts := apiPathParts(r)
	switch {
	case len(parts) == 2 && parts[0] == "steps":
		h.updateStep(w, r)
	case len(parts) == 2 && parts[0] == "documents":
		h.updateDocument(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) apiDelete(w http.ResponseWriter, r *http.Request) {
	parts := apiPathParts(r)
	switch {
	case len(parts) == 2 && parts[0] == "steps":
		h.deleteStep(w, r)
	case len(parts) == 2 && parts[0] == "documents":
		h.deleteDocument(w, r)
	default:
		http.NotFound(w, r)
	}
}

func (h Handler) listSteps(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期", "data": []ProjectStep{}})
		return
	}
	items, err := h.store.ListSteps(r.Context(), userID, projectID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取项目阶段失败", "data": []ProjectStep{}})
		return
	}
	out(w, map[string]any{"code": 0, "data": items})
}
func (h Handler) createStep(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	var input StepInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validStep(input) {
		out(w, map[string]any{"code": 1, "msg": "项目阶段参数无效"})
		return
	}
	item, err := h.store.CreateStep(r.Context(), userID, projectID, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目阶段创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) updateStep(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	var input StepInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validStep(input) {
		out(w, map[string]any{"code": 1, "msg": "项目阶段参数无效"})
		return
	}
	item, err := h.store.UpdateStep(r.Context(), userID, id, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目阶段更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) deleteStep(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	if !ok || h.store.DeleteStep(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "项目阶段删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目阶段已删除"})
}
func (h Handler) listDocuments(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期", "data": []ProjectDocument{}})
		return
	}
	items, err := h.store.ListDocuments(r.Context(), userID, projectID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取项目文档失败", "data": []ProjectDocument{}})
		return
	}
	out(w, map[string]any{"code": 0, "data": items})
}
func (h Handler) memberHours(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	report, err := h.store.GetMemberHours(r.Context(), userID, projectID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目不存在或无访问权限"})
		return
	}
	out(w, report)
}
func (h Handler) createDocument(w http.ResponseWriter, r *http.Request) {
	userID, projectID, ok := h.resourceIDs(r, "projectID")
	var input DocumentInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validDocument(input) {
		out(w, map[string]any{"code": 1, "msg": "项目文档参数无效"})
		return
	}
	item, err := h.store.CreateDocument(r.Context(), userID, projectID, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目文档创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) updateDocument(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	var input DocumentInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !validDocument(input) {
		out(w, map[string]any{"code": 1, "msg": "项目文档参数无效"})
		return
	}
	item, err := h.store.UpdateDocument(r.Context(), userID, id, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目文档更新失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) deleteDocument(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	if !ok || h.store.DeleteDocument(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "项目文档删除失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目文档已删除"})
}
func (h Handler) legacyCreateDocument(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	input, projectID, message := documentFormInput(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.CreateDocument(r.Context(), userID, projectID, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "文档创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "文档创建成功", "data": map[string]any{"id": item.ID}})
}
func (h Handler) legacyDocumentList(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期", "count": 0, "data": []ProjectDocument{}})
		return
	}
	filter := DocumentFilter{ProjectID: idQuery(r, "project_id"), Search: strings.TrimSpace(r.URL.Query().Get("keywords")), Page: positiveQuery(r, "page", 1), Limit: positiveQuery(r, "limit", 20)}
	if filter.Limit > 100 {
		filter.Limit = 100
	}
	items, count, err := h.store.ListDocumentDatalist(r.Context(), userID, filter)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取项目文档失败", "count": 0, "data": []ProjectDocument{}})
		return
	}
	if items == nil {
		items = []ProjectDocument{}
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) legacyDocumentAddForm(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	out(w, map[string]any{"code": 0, "data": map[string]any{"selected_project_id": idQuery(r, "project_id")}})
}
func (h Handler) legacyUpdateDocument(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	input, _, message := documentFormInput(r)
	if !ok || message != "" {
		out(w, map[string]any{"code": 1, "msg": "文档参数无效"})
		return
	}
	if input.FilePath == "" {
		document, err := h.store.GetDocument(r.Context(), userID, id)
		if err != nil {
			out(w, map[string]any{"code": 1, "msg": "没有权限编辑此文档"})
			return
		}
		input.FilePath = document.FilePath
	}
	if _, err := h.store.UpdateDocument(r.Context(), userID, id, input); err != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限编辑此文档"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "文档更新成功"})
}
func (h Handler) legacyDeleteDocument(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	if !ok || h.store.DeleteDocument(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限删除此文档"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "文档删除成功"})
}
func (h Handler) legacyDocumentDetail(w http.ResponseWriter, r *http.Request) {
	userID, id, ok := h.resourceIDs(r, "id")
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	document, err := h.store.GetDocument(r.Context(), userID, id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限查看此文档"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": document})
}
func documentFormInput(r *http.Request) (DocumentInput, int64, string) {
	if err := r.ParseForm(); err != nil {
		return DocumentInput{}, 0, "文档参数无效"
	}
	input := DocumentInput{Title: strings.TrimSpace(r.FormValue("title")), Content: strings.TrimSpace(r.FormValue("content")), FilePath: strings.TrimSpace(r.FormValue("file_path"))}
	projectID := formID(r, "project_id")
	if input.Title == "" {
		return DocumentInput{}, 0, "文档标题不能为空"
	}
	if projectID < 1 {
		return DocumentInput{}, 0, "请选择所属项目"
	}
	if len(input.Title) > 255 || len(input.FilePath) > 500 {
		return DocumentInput{}, 0, "文档参数无效"
	}
	return input, projectID, ""
}
func (h Handler) resourceIDs(r *http.Request, name string) (int64, int64, bool) {
	userID, ok := h.user(r)
	if !ok {
		return 0, 0, false
	}
	value := r.PathValue(name)
	if value == "" && strings.HasPrefix(r.URL.Path, "/project/api/") {
		parts := apiPathParts(r)
		switch name {
		case "projectID":
			if len(parts) > 1 && parts[0] == "projects" {
				value = parts[1]
			} else if len(parts) > 0 {
				value = parts[0]
			}
		case "id":
			if len(parts) == 2 && (parts[0] == "steps" || parts[0] == "documents") {
				value = parts[1]
			}
		}
	}
	id, err := strconv.ParseInt(value, 10, 64)
	return userID, id, err == nil && id > 0
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/project/"), "/"), "/")
	var next http.HandlerFunc
	permission := ""
	switch {
	case len(parts) == 1 && parts[0] == "add":
		next, permission = h.create, "project.add_project"
	case len(parts) == 2 && parts[1] == "edit":
		next, permission = h.update, "project.change_project"
	case len(parts) == 2 && parts[1] == "delete":
		next, permission = h.delete, "project.delete_project"
	default:
		http.NotFound(w, r)
		return
	}
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, handler)
	}
	handler.ServeHTTP(w, r)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	input, message := input(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), userID, input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "项目创建失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目创建成功", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := routeID(r)
	input, message := input(r)
	if !ok || !validID || message != "" {
		out(w, map[string]any{"code": 1, "msg": "项目参数错误"})
		return
	}
	if err := h.store.Update(r.Context(), userID, id, input); err != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限编辑此项目"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目更新成功"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, validID := routeID(r)
	if !ok || !validID || h.store.Delete(r.Context(), userID, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "没有权限删除此项目"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "项目删除成功"})
}
func input(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	v := Input{Name: strings.TrimSpace(r.FormValue("name")), Code: strings.TrimSpace(r.FormValue("code")), Description: strings.TrimSpace(r.FormValue("description")), CategoryID: formID(r, "category_id"), CustomerID: formID(r, "customer_id"), ManagerID: formID(r, "manager_id"), DepartmentID: formID(r, "department_id"), StartDate: r.FormValue("start_date"), EndDate: r.FormValue("end_date"), Budget: decimal(r.FormValue("budget")), ActualCost: decimal(r.FormValue("actual_cost")), Priority: formInt(r, "priority"), Status: formInt(r, "status"), Progress: formInt(r, "progress"), MemberIDs: memberIDs(r.FormValue("participant_ids"))}
	if v.Budget == "" {
		v.Budget = "0"
	}
	if v.ActualCost == "" {
		v.ActualCost = "0"
	}
	if v.Name == "" || v.Code == "" || v.CustomerID < 1 || !validDate(v.StartDate) || !validDate(v.EndDate) || v.EndDate < v.StartDate || v.Budget == "" || v.ActualCost == "" || v.Priority < 1 || v.Priority > 4 || v.Status < 1 || v.Status > 5 || v.Progress < 0 || v.Progress > 100 {
		return Input{}, "请填写所有必填字段"
	}
	return v, ""
}
func decimal(value string) string {
	if _, err := strconv.ParseFloat(value, 64); err != nil || strings.HasPrefix(value, "-") {
		return ""
	}
	return value
}
func validDate(value string) bool { _, err := time.Parse("2006-01-02", value); return err == nil }
func memberIDs(value string) []int64 {
	var ids []int64
	for _, raw := range strings.Split(value, ",") {
		if id, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64); err == nil && id > 0 {
			ids = append(ids, id)
		}
	}
	return ids
}
func formID(r *http.Request, name string) int64 {
	value, _ := strconv.ParseInt(r.FormValue(name), 10, 64)
	return value
}
func formInt(r *http.Request, name string) int {
	value, _ := strconv.Atoi(r.FormValue(name))
	return value
}
func intQuery(r *http.Request, name string) int {
	value, _ := strconv.Atoi(r.URL.Query().Get(name))
	return value
}
func idQuery(r *http.Request, name string) int64 {
	value, _ := strconv.ParseInt(r.URL.Query().Get(name), 10, 64)
	return value
}
func positiveQuery(r *http.Request, name string, fallback int) int {
	value := intQuery(r, name)
	if value < 1 {
		return fallback
	}
	return value
}
func routeID(r *http.Request) (int64, bool) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/project/"), "/"), "/")
	if len(parts) != 2 {
		return 0, false
	}
	value, err := strconv.ParseInt(parts[0], 10, 64)
	return value, err == nil && value > 0
}
func detailRouteID(r *http.Request) (int64, bool) {
	value, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return value, err == nil && value > 0
}
func out(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
