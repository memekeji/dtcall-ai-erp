package officecore

import (
	"database/sql"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	base := "/system/admin_office/notice/"
	h.handle(mux, "GET "+base, "system.view_notice", h.list)
	h.handle(mux, "GET "+base+"{id}/", "system.view_notice", h.detail)
	mux.HandleFunc("POST "+base+"{rest...}", h.action)
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 1 && parts[0] == "create" {
		h.authorized("system.add_notice", h.save).ServeHTTP(w, r)
		return
	}
	if len(parts) != 2 {
		http.NotFound(w, r)
		return
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	if err != nil || id < 1 {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", parts[0])
	switch parts[1] {
	case "update":
		h.authorized("system.change_notice", h.save).ServeHTTP(w, r)
	case "delete":
		h.authorized("system.delete_notice", h.delete).ServeHTTP(w, r)
	case "publish":
		h.authorized("system.change_notice", h.publish).ServeHTTP(w, r)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) authorized(permission string, next http.HandlerFunc) http.Handler {
	if h.authorizer != nil {
		return h.authorizer.Require(permission, next)
	}
	return next
}

func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, next)
	}
	mux.Handle(pattern, handler)
}
func (h Handler) actor(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.actor(r); !ok {
		unauthorized(w)
		return
	}
	query := r.URL.Query()
	items, count, err := h.store.List(r.Context(), NoticeFilter{Search: first(query.Get("keywords"), query.Get("search")), NoticeType: strings.TrimSpace(query.Get("notice_type")), Published: strings.TrimSpace(query.Get("is_published")), Page: positive(query.Get("page"), 1), Limit: positive(first(query.Get("limit"), query.Get("page_size")), 20)})
	if err != nil {
		reply(w, http.StatusInternalServerError, map[string]any{"code": 1, "msg": "公告加载失败", "count": 0, "data": []Notice{}})
		return
	}
	reply(w, http.StatusOK, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.actor(r); !ok {
		unauthorized(w)
		return
	}
	item, err := h.store.Get(r.Context(), pathID(r))
	if err != nil {
		reply(w, http.StatusNotFound, map[string]any{"code": 1, "msg": "公告不存在"})
		return
	}
	reply(w, http.StatusOK, map[string]any{"code": 0, "data": item})
}
func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	actor, ok := h.actor(r)
	if !ok {
		unauthorized(w)
		return
	}
	if err := r.ParseForm(); err != nil {
		reply(w, http.StatusBadRequest, map[string]any{"code": 1, "msg": "请求数据无效"})
		return
	}
	input := NoticeInput{ID: pathID(r), Title: strings.TrimSpace(r.FormValue("title")), Content: strings.TrimSpace(r.FormValue("content")), NoticeType: strings.TrimSpace(r.FormValue("notice_type")), Top: checked(r.FormValue("is_top")), Published: checked(r.FormValue("is_published")), ExpireTime: strings.TrimSpace(r.FormValue("expire_time")), DepartmentIDs: ids(first(r.FormValue("target_department_ids"), r.FormValue("target_departments"))), UserIDs: ids(first(r.FormValue("target_user_ids"), r.FormValue("target_users")))}
	if input.NoticeType == "" {
		input.NoticeType = "company"
	}
	if len([]rune(input.Title)) < 5 {
		reply(w, http.StatusBadRequest, map[string]any{"code": 1, "msg": "公告标题长度不能少于5个字符"})
		return
	}
	if input.Content == "" || !validNoticeType(input.NoticeType) {
		reply(w, http.StatusBadRequest, map[string]any{"code": 1, "msg": "请填写有效的公告标题、内容和类型"})
		return
	}
	item, err := h.store.Save(r.Context(), actor, input)
	if err != nil {
		reply(w, http.StatusInternalServerError, map[string]any{"code": 1, "msg": "公告保存失败"})
		return
	}
	message := "公告创建成功"
	if input.ID > 0 {
		message = "公告更新成功"
	}
	reply(w, http.StatusOK, map[string]any{"code": 0, "msg": message, "data": item})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.actor(r); !ok {
		unauthorized(w)
		return
	}
	if err := h.store.Delete(r.Context(), pathID(r)); err != nil {
		reply(w, http.StatusNotFound, map[string]any{"code": 1, "msg": "公告不存在"})
		return
	}
	reply(w, http.StatusOK, map[string]any{"code": 0, "msg": "公告删除成功"})
}
func (h Handler) publish(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.actor(r); !ok {
		unauthorized(w)
		return
	}
	item, err := h.store.Publish(r.Context(), pathID(r))
	if err != nil {
		reply(w, http.StatusNotFound, map[string]any{"code": 1, "msg": "公告不存在"})
		return
	}
	reply(w, http.StatusOK, map[string]any{"code": 0, "msg": "公告发布成功", "data": item})
}

func pathID(r *http.Request) int64 { id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64); return id }
func positive(value string, fallback int) int {
	number, err := strconv.Atoi(strings.TrimSpace(value))
	if err != nil || number < 1 {
		return fallback
	}
	if number > 100 {
		return 100
	}
	return number
}
func first(values ...string) string {
	for _, value := range values {
		if strings.TrimSpace(value) != "" {
			return strings.TrimSpace(value)
		}
	}
	return ""
}
func checked(value string) bool { return value == "1" || value == "true" || value == "on" }
func ids(value string) []int64 {
	out := []int64{}
	for _, part := range strings.Split(value, ",") {
		id, err := strconv.ParseInt(strings.TrimSpace(part), 10, 64)
		if err == nil && id > 0 {
			out = append(out, id)
		}
	}
	return out
}
func validNoticeType(value string) bool {
	return value == "company" || value == "system" || value == "urgent"
}
func unauthorized(w http.ResponseWriter) {
	reply(w, http.StatusUnauthorized, map[string]any{"code": 401, "msg": "登录已过期"})
}
func reply(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}

var _ = sql.ErrNoRows
