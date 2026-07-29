package diskcore

import (
	"encoding/json"
	"io"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(m *http.ServeMux) {
	m.HandleFunc("GET /disk/personal/data/", h.list)
	m.HandleFunc("POST /disk/folder/create/", h.createFolder)
	m.HandleFunc("POST /disk/upload/", h.upload)
	m.HandleFunc("POST /disk/file/move/{id}/", h.moveFile)
	m.HandleFunc("POST /disk/folder/move/{id}/", h.moveFolder)
	m.HandleFunc("POST /disk/file/delete/{id}/", h.deleteFile)
	m.HandleFunc("POST /disk/folder/delete/{id}/", h.deleteFolder)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	parent, _ := diskID(r.URL.Query().Get("folder_id"))
	x, e := h.store.List(r.Context(), u, parent, strings.TrimSpace(r.URL.Query().Get("search")))
	if e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件列表加载失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "data": x})
}
func (h Handler) createFolder(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	_ = r.ParseForm()
	if !ok {
		diskOut(w, map[string]any{"code": 401})
		return
	}
	name := strings.TrimSpace(r.FormValue("name"))
	if name == "" {
		diskOut(w, map[string]any{"code": 1, "msg": "文件夹名称不能为空"})
		return
	}
	parent, _ := diskID(r.FormValue("parent_id"))
	x, e := h.store.CreateFolder(r.Context(), u, FolderInput{Name: name, ParentID: parent})
	if e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件夹创建失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "文件夹创建成功", "data": map[string]int64{"id": x.ID}})
}
func (h Handler) upload(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401})
		return
	}
	if e := r.ParseMultipartForm(64 << 20); e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "上传数据错误"})
		return
	}
	src, header, e := r.FormFile("file")
	if e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "请选择上传文件"})
		return
	}
	defer src.Close()
	safe := filepath.Base(header.Filename)
	dir := filepath.Join(h.uploadRoot, strconv.FormatInt(u, 10))
	if e = os.MkdirAll(dir, 0755); e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件保存失败"})
		return
	}
	name := strconv.FormatInt(time.Now().UnixNano(), 10) + "_" + safe
	path := filepath.Join(dir, name)
	dst, e := os.Create(path)
	if e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件保存失败"})
		return
	}
	size, e := io.Copy(dst, src)
	closeErr := dst.Close()
	if e != nil || closeErr != nil {
		_ = os.Remove(path)
		diskOut(w, map[string]any{"code": 1, "msg": "文件保存失败"})
		return
	}
	ext := strings.ToLower(filepath.Ext(safe))
	folder, _ := diskID(r.FormValue("folder_id"))
	x, e := h.store.Upload(r.Context(), u, UploadInput{Name: safe, OriginalName: safe, FilePath: path, FileExt: ext, FileType: diskType(ext), MimeType: mime.TypeByExtension(ext), FolderID: folder, Size: size})
	if e != nil {
		_ = os.Remove(path)
		diskOut(w, map[string]any{"code": 1, "msg": "文件记录保存失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "文件上传成功", "data": map[string]int64{"id": x.ID}})
}
func (h Handler) moveFile(w http.ResponseWriter, r *http.Request)   { h.move(w, r, true) }
func (h Handler) moveFolder(w http.ResponseWriter, r *http.Request) { h.move(w, r, false) }
func (h Handler) move(w http.ResponseWriter, r *http.Request, file bool) {
	u, ok := h.user(r)
	_ = r.ParseForm()
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	target, _ := diskID(r.FormValue("target_folder_id"))
	if !ok || e != nil || id < 1 {
		diskOut(w, map[string]any{"code": 1, "msg": "移动参数错误"})
		return
	}
	if file {
		e = h.store.MoveFile(r.Context(), u, id, target)
	} else {
		e = h.store.MoveFolder(r.Context(), u, id, target)
	}
	if e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "移动失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "移动成功"})
}
func (h Handler) deleteFile(w http.ResponseWriter, r *http.Request)   { h.delete(w, r, true) }
func (h Handler) deleteFolder(w http.ResponseWriter, r *http.Request) { h.delete(w, r, false) }
func (h Handler) delete(w http.ResponseWriter, r *http.Request, file bool) {
	u, ok := h.user(r)
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok || e != nil || id < 1 {
		diskOut(w, map[string]any{"code": 1, "msg": "删除参数错误"})
		return
	}
	if file {
		e = h.store.DeleteFile(r.Context(), u, id)
	} else {
		e = h.store.DeleteFolder(r.Context(), u, id)
	}
	if e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在或无权限"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func diskID(raw string) (*int64, bool) {
	raw = strings.TrimSpace(raw)
	if raw == "" || raw == "0" {
		return nil, true
	}
	v, e := strconv.ParseInt(raw, 10, 64)
	if e != nil || v < 1 {
		return nil, false
	}
	return &v, true
}
func diskType(e string) string {
	if strings.Contains(".pdf .doc .docx .txt .xls .xlsx .ppt .pptx", e) {
		return "document"
	}
	if strings.Contains(".jpg .jpeg .png .gif .webp", e) {
		return "image"
	}
	if strings.Contains(".mp4 .avi .mov .mkv", e) {
		return "video"
	}
	if strings.Contains(".zip .rar .7z .tar", e) {
		return "archive"
	}
	return "other"
}
func diskOut(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
