package diskcore

import (
	"encoding/json"
	"errors"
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
	m.HandleFunc("GET /disk/personal/", h.list)
	m.HandleFunc("GET /disk/personal/data/", h.list)
	m.HandleFunc("GET /disk/search/", h.search)
	m.HandleFunc("GET /disk/starred/", h.starred)
	m.HandleFunc("GET /disk/recycle/", h.recycle)
	m.HandleFunc("POST /disk/folder/create/", h.createFolder)
	m.HandleFunc("POST /disk/upload/", h.upload)
	m.HandleFunc("POST /disk/file/move/{id}/", h.moveFile)
	m.HandleFunc("POST /disk/folder/move/{id}/", h.moveFolder)
	m.HandleFunc("POST /disk/file/delete/{id}/", h.deleteFile)
	m.HandleFunc("POST /disk/folder/delete/{id}/", h.deleteFolder)
	m.HandleFunc("POST /disk/file/rename/{id}/", h.renameFile)
	m.HandleFunc("POST /disk/folder/rename/{id}/", h.renameFolder)
	m.HandleFunc("POST /disk/file/restore/{id}/", h.restoreFile)
	m.HandleFunc("POST /disk/folder/restore/{id}/", h.restoreFolder)
	m.HandleFunc("POST /disk/file/star/{id}/", h.toggleStar)
	m.HandleFunc("POST /disk/recycle/clear/", h.clearRecycle)
	m.HandleFunc("GET /disk/file/preview/{id}/", h.filePreview)
	h.registerLegacyPreviewRoutes(m)
	h.registerSharing(m)
}

func (h Handler) filePreview(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	fileID, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	store, supported := h.store.(PreviewStore)
	if !supported || err != nil || fileID < 1 {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在或无权限"})
		return
	}
	file, err := store.PreviewFile(r.Context(), userID, fileID)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在或无权限"})
		return
	}
	opened, err := h.openSharedFile(file)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在"})
		return
	}
	defer opened.Close()
	data, err := diskPreviewData(file, opened)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件预览失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": data})
}

func diskPreviewData(file File, opened *os.File) (map[string]any, error) {
	name := file.OriginalName
	if name == "" {
		name = file.Name
	}
	ext := strings.ToLower(filepath.Ext(name))
	data := map[string]any{"file_id": file.ID, "id": file.ID, "name": name, "file_ext": ext}
	downloadURL := "/disk/download/" + strconv.FormatInt(file.ID, 10) + "/"
	switch {
	case diskTextPreviewExtension(ext):
		const maxTextPreviewBytes = 2_000_000
		content, err := io.ReadAll(io.LimitReader(opened, maxTextPreviewBytes+1))
		if err != nil {
			return nil, err
		}
		truncated := len(content) > maxTextPreviewBytes
		if truncated {
			content = content[:maxTextPreviewBytes]
		}
		data["type"] = "text"
		data["content"] = string(content)
		data["encoding"] = "utf-8"
		data["truncated"] = truncated
	case diskImagePreviewExtension(ext):
		data["type"] = "image"
		data["url"] = downloadURL
		data["thumbnail_url"] = nil
		data["use_thumbnail"] = false
	case ext == ".pdf":
		data["type"] = "pdf"
		data["url"] = downloadURL
	case diskAudioPreviewExtension(ext):
		data["type"] = "audio"
		data["url"] = downloadURL
	case diskVideoPreviewExtension(ext):
		data["type"] = "video"
		data["url"] = downloadURL
	case diskOfficePreviewExtension(ext):
		data["type"] = "onlyoffice"
		data["editor_url"] = "/disk/onlyoffice/editor/" + strconv.FormatInt(file.ID, 10) + "/"
		data["download_url"] = downloadURL
	case diskArchivePreviewExtension(ext):
		data["type"] = "archive"
		data["content"] = "压缩包内容预览暂不可用，请下载后查看"
	default:
		return nil, errors.New("unsupported preview type")
	}
	return data, nil
}

func diskTextPreviewExtension(ext string) bool {
	return strings.Contains(" .txt .csv .json .xml .html .css .js .py .java .cpp .c .h .md .markdown .ini .conf .log .yaml .yml .bat .sh .ps1 .rb .php .swift .kt .go .rs .ts", " "+ext+" ")
}
func diskImagePreviewExtension(ext string) bool {
	return strings.Contains(" .jpg .jpeg .png .gif .bmp .webp .svg .ico .jfif .tiff .tif .psd .eps .ai", " "+ext+" ")
}
func diskOfficePreviewExtension(ext string) bool {
	return strings.Contains(" .doc .docx .xls .xlsx .ppt .pptx .odt .ods .odp", " "+ext+" ")
}
func diskAudioPreviewExtension(ext string) bool {
	return strings.Contains(" .mp3 .wav .ogg .flac .aac .wma .m4a .aiff .mid .midi", " "+ext+" ")
}
func diskVideoPreviewExtension(ext string) bool {
	return strings.Contains(" .mp4 .avi .mov .wmv .flv .webm .mkv .mpeg .mpg .3gp", " "+ext+" ")
}
func diskArchivePreviewExtension(ext string) bool {
	return strings.Contains(" .zip .rar .7z .tar .gz .bz2 .xz .tgz .tbz2", " "+ext+" ")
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
func (h Handler) search(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	query := strings.TrimSpace(r.URL.Query().Get("q"))
	if query == "" {
		diskOut(w, map[string]any{"code": 1, "msg": "搜索关键词不能为空"})
		return
	}
	items, err := h.store.Search(r.Context(), u, query, strings.TrimSpace(r.URL.Query().Get("type")))
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "搜索失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"query": query, "total": len(items), "results": items}})
}
func (h Handler) starred(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	items, err := h.store.ListStarred(r.Context(), u)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "收藏文件加载失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "data": map[string]any{"starred_files": items}})
}
func (h Handler) recycle(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	items, err := h.store.ListRecycle(r.Context(), u)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "回收站加载失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "data": map[string]any{"deleted_folders": items.Folders, "deleted_files": items.Files}})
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
func (h Handler) renameFile(w http.ResponseWriter, r *http.Request)   { h.rename(w, r, true) }
func (h Handler) renameFolder(w http.ResponseWriter, r *http.Request) { h.rename(w, r, false) }
func (h Handler) rename(w http.ResponseWriter, r *http.Request, file bool) {
	u, ok := h.user(r)
	_ = r.ParseForm()
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	name := strings.TrimSpace(r.FormValue("name"))
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if id < 1 || err != nil || name == "" {
		message := "文件名称不能为空"
		if !file {
			message = "文件夹名称不能为空"
		}
		diskOut(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if len([]rune(name)) > 200 {
		message := "文件名称不能超过200个字符"
		if !file {
			message = "文件夹名称不能超过200个字符"
		}
		diskOut(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if file {
		item, e := h.store.RenameFile(r.Context(), u, id, name)
		if e != nil {
			diskOut(w, map[string]any{"code": 1, "msg": "重命名失败"})
			return
		}
		diskOut(w, map[string]any{"code": 0, "msg": "重命名成功", "data": map[string]any{"id": item.ID, "name": item.Name}})
		return
	}
	item, e := h.store.RenameFolder(r.Context(), u, id, name)
	if e != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "重命名失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "重命名成功", "data": map[string]any{"id": item.ID, "name": item.Name}})
}
func (h Handler) restoreFile(w http.ResponseWriter, r *http.Request)   { h.restore(w, r, true) }
func (h Handler) restoreFolder(w http.ResponseWriter, r *http.Request) { h.restore(w, r, false) }
func (h Handler) restore(w http.ResponseWriter, r *http.Request, file bool) {
	u, ok := h.user(r)
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil || id < 1 {
		diskOut(w, map[string]any{"code": 1, "msg": "恢复参数错误"})
		return
	}
	if file {
		err = h.store.RestoreFile(r.Context(), u, id)
	} else {
		err = h.store.RestoreFolder(r.Context(), u, id)
	}
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "恢复失败"})
		return
	}
	message := "文件已恢复"
	if !file {
		message = "文件夹已恢复"
	}
	diskOut(w, map[string]any{"code": 0, "msg": message})
}
func (h Handler) toggleStar(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil || id < 1 {
		diskOut(w, map[string]any{"code": 1, "msg": "操作参数错误"})
		return
	}
	starred, err := h.store.ToggleStar(r.Context(), u, id)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "操作失败"})
		return
	}
	message := "取消收藏成功"
	if starred {
		message = "收藏成功"
	}
	diskOut(w, map[string]any{"code": 0, "msg": message, "data": map[string]bool{"is_starred": starred}})
}
func (h Handler) clearRecycle(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	counts, err := h.store.ClearRecycle(r.Context(), u)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "清空失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "回收站已清空，共删除 " + strconv.FormatInt(counts.Files, 10) + " 个文件，" + strconv.FormatInt(counts.Folders, 10) + " 个文件夹"})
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
