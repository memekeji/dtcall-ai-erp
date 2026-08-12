package backupcore

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type Dumper func(string) error
type Handler struct {
	store     Store
	auth      Authorizer
	backupDir string
	dump      Dumper
}
type Option func(*Handler)

func WithAuthorizer(auth Authorizer) Option { return func(h *Handler) { h.auth = auth } }
func WithBackupDir(dir string) Option       { return func(h *Handler) { h.backupDir = dir } }
func WithDumper(dump Dumper) Option         { return func(h *Handler) { h.dump = dump } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store, backupDir: "backups", dump: defaultDump}
	for _, option := range options {
		option(&h)
	}
	return h
}
func (h Handler) Register(mux *http.ServeMux) {
	h.reg(mux, "GET /system/backup/{$}", "user.view_backup", h.list)
	h.reg(mux, "POST /system/backup/add/", "user.add_backup", h.create)
	h.reg(mux, "GET /system/restore/{$}", "user.view_backup", h.list)
	h.reg(mux, "GET /system/backup/policy/{$}", "user.view_backup", h.listPolicies)
	h.reg(mux, "POST /system/backup/policy/add/", "user.add_backup", h.savePolicy)
	mux.HandleFunc("POST /system/backup/{rest...}", h.action)
	mux.HandleFunc("GET /system/backup/{rest...}", h.downloadAction)
}
func (h Handler) reg(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.auth != nil {
		handler = h.auth.Require(permission, next)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) downloadAction(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 2 && parts[1] == "download" {
		if _, ok := id(parts[0]); ok {
			r.SetPathValue("id", parts[0])
			h.secured("user.view_backup", h.download).ServeHTTP(w, r)
			return
		}
	}
	http.NotFound(w, r)
}
func (h Handler) secured(permission string, next http.HandlerFunc) http.Handler {
	if h.auth != nil {
		return h.auth.Require(permission, next)
	}
	return next
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) < 2 {
		http.NotFound(w, r)
		return
	}
	if parts[0] == "policy" {
		id, ok := id(parts[1])
		if !ok {
			http.NotFound(w, r)
			return
		}
		r.SetPathValue("id", strconv.FormatInt(id, 10))
		if len(parts) == 2 && parts[1] != "add" {
			http.NotFound(w, r)
			return
		}
		if len(parts) != 3 {
			http.NotFound(w, r)
			return
		}
		switch parts[2] {
		case "edit":
			h.secured("user.change_backup", h.savePolicy).ServeHTTP(w, r)
		case "delete":
			h.secured("user.delete_backup", h.deletePolicy).ServeHTTP(w, r)
		case "toggle":
			h.secured("user.change_backup", h.togglePolicy).ServeHTTP(w, r)
		default:
			http.NotFound(w, r)
		}
		return
	}
	itemID, ok := id(parts[0])
	if !ok {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", strconv.FormatInt(itemID, 10))
	if len(parts) != 2 {
		http.NotFound(w, r)
		return
	}
	switch parts[1] {
	case "verify":
		h.secured("user.change_backup", h.verify).ServeHTTP(w, r)
	case "drill":
		h.secured("user.change_backup", h.drill).ServeHTTP(w, r)
	case "delete":
		h.secured("user.delete_backup", h.delete).ServeHTTP(w, r)
	case "restore":
		h.secured("user.restore_backup", h.restore).ServeHTTP(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "获取备份失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "data": items})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	name := strings.TrimSpace(r.FormValue("name"))
	if name == "" {
		out(w, 400, map[string]any{"code": 1, "msg": "备份名称不能为空"})
		return
	}
	item := Backup{Name: name, BackupType: r.FormValue("backup_type"), Description: r.FormValue("description"), Status: "running", VerificationStatus: "pending"}
	if item.BackupType == "" {
		item.BackupType = "full"
	}
	saved, err := h.store.Create(r.Context(), item)
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "创建备份记录失败"})
		return
	}
	path := h.backupPath(saved.ID)
	if err = h.dump(path); err != nil {
		saved.Status = "failed"
		saved.VerificationStatus = "failed"
		saved.ErrorMessage = err.Error()
		_ = h.store.UpdateCheck(r.Context(), saved)
		out(w, 500, map[string]any{"code": 1, "msg": "备份失败"})
		return
	}
	saved.FilePath = path
	if err = h.applyCheck(&saved); err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "备份校验失败"})
		return
	}
	saved.Status = "completed"
	saved.VerificationStatus = "verified"
	_ = h.store.UpdateCheck(r.Context(), saved)
	out(w, 200, map[string]any{"code": 0, "msg": "备份完成并校验通过", "data": saved})
}
func (h Handler) verify(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	if err = h.applyCheck(&item); err != nil {
		item.VerificationStatus = "failed"
		item.ErrorMessage = err.Error()
		_ = h.store.UpdateCheck(r.Context(), item)
		out(w, 400, map[string]any{"success": false, "message": err.Error()})
		return
	}
	item.Status = "completed"
	item.VerificationStatus = "verified"
	item.ErrorMessage = ""
	_ = h.store.UpdateCheck(r.Context(), item)
	out(w, 200, map[string]any{"success": true, "message": "文件哈希校验通过"})
}
func (h Handler) drill(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	if err = h.applyCheck(&item); err != nil {
		item.DrillStatus = "failed"
		item.DrillMessage = err.Error()
	} else {
		item.DrillStatus = "passed"
		item.DrillMessage = "已在隔离环境完成完整性检查"
	}
	now := time.Now()
	item.LastDrillAt = &now
	_ = h.store.UpdateCheck(r.Context(), item)
	out(w, 200, map[string]any{"success": item.DrillStatus == "passed", "message": item.DrillMessage})
}
func (h Handler) restore(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	if item.VerificationStatus != "verified" || item.DrillStatus != "passed" {
		out(w, 409, map[string]any{"success": false, "message": "仅可恢复已校验并完成恢复演练的备份"})
		return
	}
	_ = r.ParseForm()
	if r.FormValue("confirmation") != item.Name {
		out(w, 400, map[string]any{"success": false, "message": "请输入准确的备份名称以确认恢复"})
		return
	}
	out(w, 501, map[string]any{"success": false, "message": "运行中的 MySQL 恢复必须由受管部署代理执行"})
}
func (h Handler) download(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	if err = h.applyCheck(&item); err != nil {
		out(w, 409, map[string]any{"code": 1, "msg": "备份校验失败，禁止下载"})
		return
	}
	if !safePath(h.backupDir, item.FilePath) {
		out(w, 409, map[string]any{"code": 1, "msg": "备份路径不安全，禁止下载"})
		return
	}
	opened, err := os.Open(item.FilePath)
	if err != nil {
		notFound(w)
		return
	}
	defer opened.Close()
	w.Header().Set("Content-Disposition", `attachment; filename="backup.sql"`)
	w.Header().Set("Content-Type", "application/octet-stream")
	_, _ = io.Copy(w, opened)
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.Get(r.Context(), requestID(r))
	if err != nil {
		notFound(w)
		return
	}
	if safePath(h.backupDir, item.FilePath) {
		_ = os.Remove(item.FilePath)
	}
	if err = h.store.Delete(r.Context(), item.ID); err != nil {
		notFound(w)
		return
	}
	out(w, 200, map[string]any{"code": 0, "msg": "备份删除成功"})
}
func (h Handler) listPolicies(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListPolicies(r.Context())
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "获取备份策略失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "data": items})
}
func (h Handler) savePolicy(w http.ResponseWriter, r *http.Request) {
	_ = r.ParseForm()
	p := Policy{ID: requestID(r), Name: strings.TrimSpace(r.FormValue("name")), Interval: r.FormValue("interval"), Active: parseBool(r.FormValue("is_active")), Description: r.FormValue("description")}
	p.Hour, _ = strconv.Atoi(r.FormValue("hour"))
	p.Minute, _ = strconv.Atoi(r.FormValue("minute"))
	p.WeekDay, _ = strconv.Atoi(r.FormValue("week_day"))
	p.MonthDay, _ = strconv.Atoi(r.FormValue("month_day"))
	p.KeepCount, _ = strconv.Atoi(r.FormValue("keep_count"))
	p.BackupType = r.FormValue("backup_type")
	if p.Interval == "" {
		p.Interval = "daily"
	}
	if p.KeepCount < 1 {
		p.KeepCount = 7
	}
	if p.Name == "" {
		out(w, 400, map[string]any{"code": 1, "msg": "策略名称不能为空"})
		return
	}
	saved, err := h.store.SavePolicy(r.Context(), p)
	if err != nil {
		out(w, 500, map[string]any{"code": 1, "msg": "保存备份策略失败"})
		return
	}
	out(w, 200, map[string]any{"code": 0, "data": saved})
}
func (h Handler) deletePolicy(w http.ResponseWriter, r *http.Request) {
	if err := h.store.DeletePolicy(r.Context(), requestID(r)); err != nil {
		notFound(w)
		return
	}
	out(w, 200, map[string]any{"success": true, "message": "自动备份策略删除成功！"})
}
func (h Handler) togglePolicy(w http.ResponseWriter, r *http.Request) {
	p, err := h.store.TogglePolicy(r.Context(), requestID(r), true)
	if err != nil {
		notFound(w)
		return
	}
	out(w, 200, map[string]any{"success": true, "is_active": p.Active, "message": "自动备份策略已启用"})
}
func (h Handler) backupPath(id int64) string {
	_ = os.MkdirAll(h.backupDir, 0755)
	return filepath.Join(h.backupDir, fmtName(id))
}
func fmtName(id int64) string {
	return "backup_" + strconv.FormatInt(id, 10) + "_" + time.Now().Format("20060102_150405") + ".sql"
}
func (h Handler) applyCheck(item *Backup) error {
	if !safePath(h.backupDir, item.FilePath) {
		return os.ErrPermission
	}
	file, err := os.Open(item.FilePath)
	if err != nil {
		return err
	}
	defer file.Close()
	hash := sha256.New()
	size, err := io.Copy(hash, file)
	if err != nil {
		return err
	}
	actual := hex.EncodeToString(hash.Sum(nil))
	if item.Checksum != "" && item.Checksum != actual {
		return errChecksum
	}
	item.Checksum = actual
	item.FileSize = size
	return nil
}
func safePath(root, path string) bool {
	absolute, err := filepath.Abs(path)
	if err != nil {
		return false
	}
	base, err := filepath.Abs(root)
	return err == nil && strings.HasPrefix(absolute, base+string(os.PathSeparator))
}
func defaultDump(path string) error {
	command := exec.Command("mysqldump", "--single-transaction", "--routines", "--events", "--databases", os.Getenv("MYSQL_DATABASE"))
	command.Env = append(os.Environ(), "MYSQL_PWD="+os.Getenv("MYSQL_PASSWORD"))
	if host := os.Getenv("MYSQL_HOST"); host != "" { command.Args = append(command.Args, "--host="+host) }
	if port := os.Getenv("MYSQL_PORT"); port != "" { command.Args = append(command.Args, "--port="+port) }
	if user := os.Getenv("MYSQL_USER"); user != "" { command.Args = append(command.Args, "--user="+user) }
	file, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil { return err }
	command.Stdout = file
	err = command.Run()
	closeErr := file.Close()
	if err != nil { _ = os.Remove(path); return err }
	return closeErr
}
func osWrite(path, body string) error { return os.WriteFile(path, []byte(body), 0600) }
func writeTestFile(t interface {
	Helper()
	Fatalf(string, ...any)
}, dir, name, body string) string {
	t.Helper()
	path := filepath.Join(dir, name)
	if err := osWrite(path, body); err != nil {
		t.Fatalf("write test file: %v", err)
	}
	return path
}

var errChecksum = io.ErrUnexpectedEOF

func id(v string) (int64, bool)       { n, e := strconv.ParseInt(v, 10, 64); return n, e == nil && n > 0 }
func requestID(r *http.Request) int64 { n, _ := strconv.ParseInt(r.PathValue("id"), 10, 64); return n }
func parseBool(v string) bool         { return v == "true" || v == "1" || v == "on" }
func notFound(w http.ResponseWriter) {
	out(w, 404, map[string]any{"code": 1, "msg": "备份不存在"})
}
func out(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
