package diskcore

import (
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

func (h Handler) registerSharing(m *http.ServeMux) {
	m.HandleFunc("GET /disk/share/", h.shared)
	m.HandleFunc("GET /disk/share/children/", h.sharedChildren)
	m.HandleFunc("GET /disk/share/create/", h.shareCreateForm)
	m.HandleFunc("POST /disk/share/create/", h.createShare)
	m.HandleFunc("POST /disk/share/manage/", h.manageShare)
	m.HandleFunc("GET /disk/share/view/{shareCode}/", h.shareView)
	m.HandleFunc("POST /disk/share/view/{shareCode}/", h.shareView)
	m.HandleFunc("GET /disk/share/preview/{id}/", h.sharePreview)
	m.HandleFunc("GET /disk/share/download/", h.shareDownload)
	m.HandleFunc("POST /disk/share/download/", h.shareDownload)
	m.HandleFunc("POST /disk/share/action/", h.shareAction)
	m.HandleFunc("GET /disk/share/folder/", h.shareFolder)
	m.HandleFunc("GET /disk/permission/", h.permissionManage)
	m.HandleFunc("GET /disk/permission/manage/", h.permissionManageLegacy)
	m.HandleFunc("POST /disk/permission/user/", h.permissionUser)
	m.HandleFunc("POST /disk/permission/user/remove/", h.permissionUserRemove)
	m.HandleFunc("GET /disk/permission/user/list/", h.permissionUserList)
	m.HandleFunc("GET /disk/permission/user/list/existing/", h.permissionUsersExisting)
	m.HandleFunc("GET /disk/permission/user/add/", h.permissionAdd)
	m.HandleFunc("POST /disk/permission/dept/", h.permissionDepartment)
	m.HandleFunc("POST /disk/permission/dept/remove/", h.permissionDepartmentRemove)
	m.HandleFunc("GET /disk/permission/dept/list/existing/", h.permissionDepartmentsExisting)
	m.HandleFunc("GET /disk/permission/dept/add/", h.permissionAdd)
	m.HandleFunc("POST /disk/permission/save/", h.permissionSave)
}

func (h Handler) requireSharing(w http.ResponseWriter, r *http.Request) (ShareStore, int64, bool) {
	u, ok := h.user(r)
	if !ok {
		diskOut(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return nil, 0, false
	}
	s, ok := h.sharing()
	if !ok {
		diskOut(w, map[string]any{"code": 1, "msg": "网盘共享服务不可用"})
		return nil, 0, false
	}
	return s, u, true
}

func (h Handler) shared(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	parent, valid := diskID(r.URL.Query().Get("folder_id"))
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	items, err := s.ListShared(r.Context(), u, parent)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "共享文件加载失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": items})
}

func (h Handler) sharedChildren(w http.ResponseWriter, r *http.Request) { h.shared(w, r) }

func (h Handler) shareCreateForm(w http.ResponseWriter, r *http.Request) {
	s, userID, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	itemID, valid := diskRequiredID(r.URL.Query().Get("id"))
	if !valid || !diskItemType(r.URL.Query().Get("type")) {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	shareType := r.URL.Query().Get("type")
	shares, err := s.ListItemShares(r.Context(), userID, shareType, itemID)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "分享记录加载失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"id": itemID, "type": shareType, "existing_shares": shares}})
}

func (h Handler) createShare(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	_ = r.ParseForm()
	itemID, valid := diskRequiredID(r.FormValue("id"))
	if !valid || !diskItemType(r.FormValue("type")) {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	shareID, hasShareID := diskID(r.FormValue("share_id"))
	expireDays, _ := strconv.Atoi(strings.TrimSpace(r.FormValue("expire_days")))
	accessLimit, _ := strconv.ParseInt(strings.TrimSpace(r.FormValue("access_limit")), 10, 64)
	downloadLimit, _ := strconv.ParseInt(strings.TrimSpace(r.FormValue("download_limit")), 10, 64)
	input := ShareInput{
		ID: shareID, ShareType: r.FormValue("type"), ItemID: itemID, Password: r.FormValue("password"), ExpireDays: expireDays,
		KeepExpireTime: r.FormValue("keep_expire_time") == "1", KeepPassword: r.FormValue("keep_password") == "1",
		PermissionType: diskSharePermission(r.FormValue("permission_type")), AllowDownload: diskBool(r.FormValue("allow_download")),
		AllowPreview: diskBoolDefault(r.FormValue("allow_preview"), true), AllowCopy: diskBoolDefault(r.FormValue("allow_copy"), true),
		AllowScreenshot: diskBoolDefault(r.FormValue("allow_screenshot"), true), AccessLimit: maxDiskInt(accessLimit), DownloadLimit: maxDiskInt(downloadLimit),
		IsActive: diskBoolDefault(r.FormValue("is_active"), true),
	}
	if !hasShareID {
		input.ID = nil
	}
	share, err := s.CreateShare(r.Context(), u, input)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "创建分享失败"})
		return
	}
	message := "分享创建成功"
	if input.ID != nil {
		message = "分享更新成功"
	}
	diskOut(w, map[string]any{"code": 0, "msg": message, "data": share})
}

func (h Handler) manageShare(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	_ = r.ParseForm()
	id, valid := diskRequiredID(r.FormValue("share_id"))
	action := strings.TrimSpace(r.FormValue("action"))
	if !valid || (action != "enable" && action != "disable" && action != "delete") {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	if err := s.ManageShare(r.Context(), u, id, action); err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "操作失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "分享管理成功"})
}

func (h Handler) shareView(w http.ResponseWriter, r *http.Request) {
	s, ok := h.sharing()
	if !ok {
		diskOut(w, map[string]any{"code": 1, "msg": "网盘共享服务不可用"})
		return
	}
	_ = r.ParseForm()
	code := strings.TrimSpace(r.PathValue("shareCode"))
	if code == "" {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	share, err := s.AuthorizeExternalShare(r.Context(), code, diskShareCredential(r, code), diskClientIP(r), "view")
	if err != nil {
		if err == ErrSharePassword {
			diskOut(w, map[string]any{"code": 2, "msg": "请先验证密码", "need_password": true})
			return
		}
		diskOut(w, map[string]any{"code": 1, "msg": "分享不存在、已过期或访问受限"})
		return
	}
	if password := r.FormValue("password"); password != "" {
		http.SetCookie(w, &http.Cookie{Name: "disk_share_auth_" + code, Value: "sha256:" + shareHash(password), Path: "/disk/share/", MaxAge: 12 * 60 * 60, HttpOnly: true, SameSite: http.SameSiteLaxMode})
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": share})
}

func (h Handler) shareDownload(w http.ResponseWriter, r *http.Request) {
	s, ok := h.sharing()
	if !ok {
		diskOut(w, map[string]any{"code": 1, "msg": "网盘共享服务不可用"})
		return
	}
	_ = r.ParseForm()
	code := strings.TrimSpace(r.FormValue("share_code"))
	fileID, valid := diskRequiredID(r.FormValue("file_id"))
	preview := r.FormValue("preview") == "1"
	if code == "" || !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	share, err := s.AuthorizeExternalShare(r.Context(), code, diskShareCredential(r, code), diskClientIP(r), diskShareIntent(preview))
	if err != nil {
		diskShareAuthorizationError(w, err)
		return
	}
	if r.Method == http.MethodPost {
		diskOut(w, map[string]any{"code": 0, "msg": "下载授权成功", "data": map[string]string{"download_url": r.URL.Path + "?share_code=" + code + "&file_id=" + strconv.FormatInt(fileID, 10)}})
		return
	}
	file, err := s.DownloadShareFile(r.Context(), share, fileID, preview)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不属于此分享或已不存在"})
		return
	}
	opened, err := h.openSharedFile(file)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在"})
		return
	}
	defer opened.Close()
	if !preview {
		if err := s.RecordShareDownload(r.Context(), share, fileID); err != nil {
			diskShareAuthorizationError(w, err)
			return
		}
	}
	h.serveOpenedSharedFile(w, r, opened, file, preview)
}

func (h Handler) sharePreview(w http.ResponseWriter, r *http.Request) {
	s, ok := h.sharing()
	if !ok {
		diskOut(w, map[string]any{"code": 1, "msg": "网盘共享服务不可用"})
		return
	}
	code := strings.TrimSpace(r.URL.Query().Get("share_code"))
	fileID, valid := diskRequiredID(r.PathValue("id"))
	if code == "" || !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	share, err := s.AuthorizeExternalShare(r.Context(), code, diskShareCredential(r, code), diskClientIP(r), "preview")
	if err != nil {
		diskShareAuthorizationError(w, err)
		return
	}
	file, err := s.DownloadShareFile(r.Context(), share, fileID, true)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不属于此分享或已不存在"})
		return
	}
	opened, err := h.openSharedFile(file)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在"})
		return
	}
	if err := opened.Close(); err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在"})
		return
	}
	url := "/disk/share/download/?share_code=" + code + "&file_id=" + strconv.FormatInt(fileID, 10) + "&preview=1"
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": diskSharePreviewData(file, code, url)})
}

func (h Handler) shareAction(w http.ResponseWriter, r *http.Request) {
	s, ok := h.sharing()
	if !ok {
		diskOut(w, map[string]any{"code": 1, "msg": "网盘共享服务不可用"})
		return
	}
	_ = r.ParseForm()
	action, code := strings.TrimSpace(r.FormValue("action")), strings.TrimSpace(r.FormValue("share_code"))
	if code == "" || (action != "copy" && action != "screenshot") {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	share, err := s.AuthorizeExternalShare(r.Context(), code, diskShareCredential(r, code), diskClientIP(r), "check")
	if err != nil {
		diskShareAuthorizationError(w, err)
		return
	}
	allowed, err := s.RecordShareAction(r.Context(), share, action)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "记录失败"})
		return
	}
	if !allowed {
		diskOut(w, map[string]any{"code": 1, "msg": "当前分享禁止此操作"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "操作记录成功"})
}

func (h Handler) shareFolder(w http.ResponseWriter, r *http.Request) {
	s, ok := h.sharing()
	if !ok {
		diskOut(w, map[string]any{"code": 1, "msg": "网盘共享服务不可用"})
		return
	}
	code := strings.TrimSpace(r.URL.Query().Get("share_code"))
	if code == "" {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	share, err := s.AuthorizeExternalShare(r.Context(), code, diskShareCredential(r, code), diskClientIP(r), "check")
	if err != nil {
		diskShareAuthorizationError(w, err)
		return
	}
	folder, valid := diskID(r.URL.Query().Get("folder_id"))
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	items, err := s.ListShareFolder(r.Context(), share, folder)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件夹不在分享范围内"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": items})
}

func (h Handler) permissionManage(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	typ, id, valid := diskPermissionTarget(r)
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	users, err := s.ListPermissionUsers(r.Context(), u, typ, id)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "权限目标不存在"})
		return
	}
	departments, err := s.ListPermissionDepartments(r.Context(), u, typ, id)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "权限目标不存在"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"users": diskPermissionUsers(users), "departments": diskPermissionDepartments(departments)}})
}

func (h Handler) permissionManageLegacy(w http.ResponseWriter, r *http.Request) {
	if _, _, ok := h.requireSharing(w, r); !ok {
		return
	}
	_, _, valid := diskPermissionTarget(r)
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	typ, id, _ := diskPermissionTarget(r)
	http.Redirect(w, r, "/disk/permission/?type="+typ+"&id="+strconv.FormatInt(id, 10), http.StatusFound)
}

func (h Handler) permissionUser(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	_ = r.ParseForm()
	typ, id, valid := diskPermissionTarget(r)
	perms, parsed := diskPermissionInputs(r.FormValue("permissions"), r.FormValue("user_id"), r.FormValue("permission_level"))
	if !valid || !parsed || len(perms) == 0 {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	if err := s.SetUserPermissions(r.Context(), u, typ, id, perms); err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "设置失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "权限设置成功"})
}

func (h Handler) permissionUserRemove(w http.ResponseWriter, r *http.Request) {
	h.permissionRemove(w, r, true)
}
func (h Handler) permissionDepartmentRemove(w http.ResponseWriter, r *http.Request) {
	h.permissionRemove(w, r, false)
}
func (h Handler) permissionRemove(w http.ResponseWriter, r *http.Request, user bool) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	_ = r.ParseForm()
	typ, id, valid := diskPermissionTarget(r)
	key := "dept_id"
	if user {
		key = "user_id"
	}
	target, targetValid := diskRequiredID(r.FormValue(key))
	if !valid || !targetValid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	var err error
	if user {
		err = s.RemoveUserPermission(r.Context(), u, typ, id, target)
	} else {
		err = s.RemoveDepartmentPermission(r.Context(), u, typ, id, target)
	}
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "移除失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "权限移除成功"})
}

func (h Handler) permissionUserList(w http.ResponseWriter, r *http.Request) {
	s, _, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	dept, valid := diskRequiredID(r.URL.Query().Get("dept_id"))
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	users, err := s.ListDepartmentUsers(r.Context(), dept)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "获取用户失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"users": diskPermissionUsers(users)}})
}

func (h Handler) permissionUsersExisting(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	typ, id, valid := diskPermissionTarget(r)
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	users, err := s.ListPermissionUsers(r.Context(), u, typ, id)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "获取已有权限用户失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"users": diskPermissionUsers(users)}})
}

func (h Handler) permissionDepartment(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	_ = r.ParseForm()
	typ, id, valid := diskPermissionTarget(r)
	perms, parsed := diskPermissionInputs(r.FormValue("permissions"), r.FormValue("dept_id"), r.FormValue("permission_level"))
	if !valid || !parsed || len(perms) == 0 {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	if err := s.SetDepartmentPermissions(r.Context(), u, typ, id, perms); err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "设置失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "权限设置成功"})
}

func (h Handler) permissionDepartmentsExisting(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	typ, id, valid := diskPermissionTarget(r)
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	items, err := s.ListPermissionDepartments(r.Context(), u, typ, id)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "获取已有权限部门失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "success", "data": map[string]any{"departments": diskPermissionDepartments(items)}})
}

func (h Handler) permissionSave(w http.ResponseWriter, r *http.Request) {
	s, u, ok := h.requireSharing(w, r)
	if !ok {
		return
	}
	_ = r.ParseForm()
	typ, id, valid := diskPermissionTarget(r)
	if !valid {
		diskOut(w, map[string]any{"code": 1, "msg": "参数错误"})
		return
	}
	if err := s.SetPublic(r.Context(), u, typ, id, diskBool(r.FormValue("is_public"))); err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	diskOut(w, map[string]any{"code": 0, "msg": "权限设置保存成功"})
}

func (h Handler) permissionAdd(w http.ResponseWriter, r *http.Request) {
	_, _, ok := h.requireSharing(w, r)
	if ok {
		diskOut(w, map[string]any{"code": 0, "msg": "success"})
	}
}

func (h Handler) openSharedFile(file File) (*os.File, error) {
	path, err := h.sharedFilePath(file)
	if err != nil {
		return nil, err
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	return f, nil
}

func (h Handler) serveOpenedSharedFile(w http.ResponseWriter, r *http.Request, f *os.File, file File, preview bool) {
	if preview {
		w.Header().Set("Content-Disposition", "inline; filename=\""+filepath.Base(file.OriginalName)+"\"")
	} else {
		w.Header().Set("Content-Disposition", "attachment; filename=\""+filepath.Base(file.OriginalName)+"\"")
	}
	http.ServeContent(w, r, filepath.Base(file.OriginalName), time.Time{}, f)
}

func (h Handler) serveSharedFile(w http.ResponseWriter, r *http.Request, file File, preview bool) {
	f, err := h.openSharedFile(file)
	if err != nil {
		diskOut(w, map[string]any{"code": 1, "msg": "文件不存在"})
		return
	}
	defer f.Close()
	h.serveOpenedSharedFile(w, r, f, file, preview)
}

func diskPermissionUsers(users []PermissionUser) []map[string]any {
	out := make([]map[string]any, 0, len(users))
	for _, user := range users {
		out = append(out, map[string]any{
			"id": user.ID, "username": user.Username, "name": user.Name, "permission_level": user.PermissionLevel,
			"department": map[string]any{"id": user.DepartmentID, "title": user.Department},
		})
	}
	return out
}

func diskPermissionDepartments(departments []PermissionDepartment) []map[string]any {
	out := make([]map[string]any, 0, len(departments))
	for _, department := range departments {
		out = append(out, map[string]any{"id": department.ID, "name": department.Name, "title": department.Name, "permission_level": department.PermissionLevel})
	}
	return out
}

func diskSharePreviewData(file File, code, previewURL string) map[string]any {
	name := file.OriginalName
	if name == "" {
		name = file.Name
	}
	data := map[string]any{
		"id": file.ID, "file_id": file.ID, "name": name, "preview_type": file.FileType,
		"file_type": file.FileType, "file_size": file.FileSize, "url": previewURL, "download_url": previewURL,
	}
	switch strings.ToLower(filepath.Ext(name)) {
	case ".pdf":
		data["type"] = "pdf"
	case ".txt", ".md", ".csv", ".log":
		data["type"] = "text"
	case ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp":
		data["type"] = "image"
		data["thumbnail_url"] = nil
		data["use_thumbnail"] = false
	case ".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma":
		data["type"] = "audio"
	case ".mp4", ".avi", ".mov", ".wmv", ".flv", ".mkv", ".webm":
		data["type"] = "video"
	case ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2":
		data["type"] = "archive"
	default:
		data["type"] = "onlyoffice"
		data["editor_url"] = "/disk/onlyoffice/editor/" + strconv.FormatInt(file.ID, 10) + "/?share_code=" + code
	}
	return data
}

func (h Handler) sharedFilePath(file File) (string, error) {
	root, err := filepath.Abs(h.uploadRoot)
	if err != nil {
		return "", err
	}
	path, err := filepath.Abs(filepath.Clean(file.FilePath))
	if err != nil {
		return "", err
	}
	if !diskPathWithinRoot(root, path) {
		return "", errors.New("shared file path is outside upload root")
	}
	containsLink, err := diskPathContainsSymbolicLink(root, path, os.Lstat)
	if err != nil {
		return "", err
	}
	if containsLink {
		return "", errors.New("shared file path contains a symbolic link")
	}
	root, err = filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	path, err = filepath.EvalSymlinks(path)
	if err != nil {
		return "", err
	}
	if !diskPathWithinRoot(root, path) {
		return "", errors.New("shared file symlink escapes upload root")
	}
	return path, nil
}

func diskPathWithinRoot(root, path string) bool {
	rel, err := filepath.Rel(root, path)
	return err == nil && rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator)) && !filepath.IsAbs(rel)
}

func diskPathContainsSymbolicLink(root, path string, lstat func(string) (os.FileInfo, error)) (bool, error) {
	rel, err := filepath.Rel(root, path)
	if err != nil {
		return false, err
	}
	current := root
	for _, component := range strings.Split(rel, string(filepath.Separator)) {
		if component == "" || component == "." {
			continue
		}
		current = filepath.Join(current, component)
		info, err := lstat(current)
		if err != nil {
			return false, err
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return true, nil
		}
	}
	return false, nil
}

func diskPermissionTarget(r *http.Request) (string, int64, bool) {
	typ := strings.TrimSpace(r.FormValue("type"))
	if typ == "" {
		typ = strings.TrimSpace(r.FormValue("item_type"))
	}
	id := r.FormValue("id")
	if id == "" {
		id = r.FormValue("item_id")
	}
	parsed, valid := diskRequiredID(id)
	return typ, parsed, valid && diskItemType(typ)
}

func diskPermissionInputs(raw, singleID, level string) ([]PermissionInput, bool) {
	if strings.TrimSpace(raw) != "" {
		var items []struct {
			UserID          int64 `json:"user_id"`
			DepartmentID    int64 `json:"dept_id"`
			PermissionLevel int   `json:"permission_level"`
		}
		if json.Unmarshal([]byte(raw), &items) != nil {
			return nil, false
		}
		out := make([]PermissionInput, 0, len(items))
		for _, item := range items {
			id := item.UserID
			if id == 0 {
				id = item.DepartmentID
			}
			if id > 0 {
				out = append(out, PermissionInput{ID: id, Level: diskPermissionLevel(item.PermissionLevel)})
			}
		}
		return out, len(out) > 0
	}
	id, valid := diskRequiredID(singleID)
	if !valid {
		return nil, false
	}
	parsed, _ := strconv.Atoi(level)
	return []PermissionInput{{ID: id, Level: diskPermissionLevel(parsed)}}, true
}

func diskRequiredID(raw string) (int64, bool) {
	v, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	return v, err == nil && v > 0
}
func diskItemType(v string) bool { return v == "file" || v == "folder" }
func diskPermissionLevel(v int) int {
	if v < 1 || v > 3 {
		return 1
	}
	return v
}
func diskSharePermission(v string) string {
	if v == "view" || v == "download" || v == "edit" {
		return v
	}
	return "download"
}
func diskBool(v string) bool { return v == "1" || v == "true" || v == "on" }
func diskBoolDefault(v string, fallback bool) bool {
	if strings.TrimSpace(v) == "" {
		return fallback
	}
	return diskBool(v)
}
func maxDiskInt(v int64) int64 {
	if v < 0 {
		return 0
	}
	return v
}
func diskShareIntent(preview bool) string {
	if preview {
		return "preview"
	}
	return "download"
}
func diskClientIP(r *http.Request) string {
	if forwarded := strings.TrimSpace(strings.Split(r.Header.Get("X-Forwarded-For"), ",")[0]); forwarded != "" {
		return forwarded
	}
	if realIP := strings.TrimSpace(r.Header.Get("X-Real-IP")); realIP != "" {
		return realIP
	}
	host, _, err := net.SplitHostPort(strings.TrimSpace(r.RemoteAddr))
	if err == nil {
		return host
	}
	return strings.TrimSpace(r.RemoteAddr)
}
func diskShareCredential(r *http.Request, code string) string {
	if password := r.FormValue("password"); password != "" {
		return password
	}
	if cookie, err := r.Cookie("disk_share_auth_" + code); err == nil {
		return cookie.Value
	}
	return ""
}
func diskShareAuthorizationError(w http.ResponseWriter, err error) {
	if err == ErrSharePassword {
		diskOut(w, map[string]any{"code": 2, "msg": "请先验证密码", "need_password": true})
		return
	}
	diskOut(w, map[string]any{"code": 1, "msg": "没有权限、分享已过期或访问受限"})
}
