package personalnote

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct {
	store       Store
	authorizer  Authorizer
	currentUser CurrentUser
}
type Option func(*Handler)

func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /personal/note/", "personal.view_personalnote", h.list)
	mux.HandleFunc("POST /personal/note/", h.mutateRoute)
}
func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	mux.Handle(pattern, wrapped)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	page := positive(r.URL.Query().Get("page"), 1)
	limit := positive(r.URL.Query().Get("limit"), 20)
	items, count, err := h.store.List(r.Context(), userID, ListFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Category: strings.TrimSpace(r.URL.Query().Get("category")), Page: page, Limit: limit})
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "笔记数据加载失败", "count": 0, "data": []Note{}})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	input, message := parseInput(r)
	if message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), userID, input)
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "笔记保存成功！", "data": map[string]any{"id": item.ID}})
}
func (h Handler) mutateRoute(w http.ResponseWriter, r *http.Request) {
	segments := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/note/"), "/"), "/")
	var next http.HandlerFunc
	var permission string
	if len(segments) == 1 && segments[0] == "add" {
		next, permission = h.create, "personal.add_personalnote"
	}
	if len(segments) == 2 && (segments[1] == "edit" || segments[1] == "delete") {
		if segments[1] == "edit" {
			next, permission = h.update, "personal.change_personalnote"
		} else {
			next, permission = h.delete, "personal.delete_personalnote"
		}
	}
	if next == nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "笔记不存在"})
		return
	}
	var handler http.Handler = next
	if h.authorizer != nil {
		handler = h.authorizer.Require(permission, handler)
	}
	handler.ServeHTTP(w, r)
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) { h.mutate(w, r, false) }
func (h Handler) delete(w http.ResponseWriter, r *http.Request) { h.mutate(w, r, true) }
func (h Handler) mutate(w http.ResponseWriter, r *http.Request, remove bool) {
	userID, ok := h.user(r)
	id, idOK := id(r)
	if !ok || !idOK {
		writeJSON(w, map[string]any{"code": 1, "msg": "笔记不存在"})
		return
	}
	var err error
	if remove {
		err = h.store.Delete(r.Context(), userID, id)
	} else {
		var input NoteInput
		var message string
		input, message = parseInput(r)
		if message != "" {
			writeJSON(w, map[string]any{"code": 1, "msg": message})
			return
		}
		err = h.store.Update(r.Context(), userID, id, input)
	}
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "笔记不存在"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": map[bool]string{true: "笔记删除成功！", false: "笔记保存成功！"}[remove]})
}
func parseInput(r *http.Request) (NoteInput, string) {
	input := NoteInput{Title: strings.TrimSpace(r.FormValue("title")), Content: strings.TrimSpace(r.FormValue("content")), Category: r.FormValue("category"), Tags: strings.TrimSpace(r.FormValue("tags")), Important: truthy(r.FormValue("is_important")), Private: truthy(r.FormValue("is_private"))}
	if input.Title == "" || input.Content == "" {
		return NoteInput{}, "请填写笔记标题和内容"
	}
	allowed := map[string]bool{"work": true, "study": true, "meeting": true, "idea": true, "other": true}
	if !allowed[input.Category] {
		return NoteInput{}, "笔记分类错误"
	}
	return input, ""
}
func truthy(value string) bool { return value == "true" || value == "1" || value == "on" }
func id(r *http.Request) (int64, bool) {
	raw := r.PathValue("id")
	if raw == "" {
		segments := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/note/"), "/"), "/")
		if len(segments) == 2 {
			raw = segments[0]
		}
	}
	value, err := strconv.ParseInt(raw, 10, 64)
	return value, err == nil && value > 0
}
func positive(value string, fallback int) int {
	number, err := strconv.Atoi(value)
	if err != nil || number < 1 {
		return fallback
	}
	return number
}
func writeJSON(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
