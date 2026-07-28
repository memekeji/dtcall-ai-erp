package personalcontact

import (
	"encoding/json"
	"net/http"
	"net/mail"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /personal/contact/", "personal.view_personalcontact", h.list)
	mux.HandleFunc("POST /personal/contact/", h.mutateRoute)
}

func (h Handler) handle(mux *http.ServeMux, pattern, permission string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	mux.Handle(pattern, wrapped)
}
func (h Handler) user(request *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(request)
}
func (h Handler) list(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	items, count, err := h.store.List(request.Context(), userID, strings.TrimSpace(request.URL.Query().Get("search")))
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "联系人数据加载失败", "count": 0, "data": []Contact{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) mutateRoute(writer http.ResponseWriter, request *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(request.URL.Path, "/personal/contact/"), "/"), "/")
	var next http.HandlerFunc
	var permission string
	if len(parts) == 1 && parts[0] == "add" {
		next, permission = h.create, "personal.add_personalcontact"
	}
	if len(parts) == 2 && parts[1] == "edit" {
		next, permission = h.update, "personal.change_personalcontact"
	}
	if len(parts) == 2 && parts[1] == "delete" {
		next, permission = h.delete, "personal.delete_personalcontact"
	}
	if next == nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "联系人不存在"})
		return
	}
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require(permission, wrapped)
	}
	wrapped.ServeHTTP(writer, request)
}
func (h Handler) create(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	input, message := parseInput(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if message != "" {
		writeJSON(writer, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(request.Context(), userID, input)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "联系人保存成功！", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	id, idOK := contactID(request)
	input, message := parseInput(request)
	if !ok || !idOK || message != "" {
		writeJSON(writer, map[string]any{"code": 1, "msg": "联系人参数错误"})
		return
	}
	if err := h.store.Update(request.Context(), userID, id, input); err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "联系人不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "联系人保存成功！"})
}
func (h Handler) delete(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.user(request)
	id, idOK := contactID(request)
	if !ok || !idOK || h.store.Delete(request.Context(), userID, id) != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "联系人不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "联系人删除成功！"})
}
func parseInput(request *http.Request) (Input, string) {
	input := Input{Name: strings.TrimSpace(request.FormValue("name")), Company: strings.TrimSpace(request.FormValue("company")), Position: strings.TrimSpace(request.FormValue("position")), Phone: strings.TrimSpace(request.FormValue("phone")), Mobile: strings.TrimSpace(request.FormValue("mobile")), Email: strings.TrimSpace(request.FormValue("email")), Address: strings.TrimSpace(request.FormValue("address")), Notes: strings.TrimSpace(request.FormValue("notes")), Tags: strings.TrimSpace(request.FormValue("tags")), Important: truthy(request.FormValue("is_important"))}
	if input.Name == "" {
		return Input{}, "请填写联系人姓名"
	}
	if input.Email != "" {
		if _, err := mail.ParseAddress(input.Email); err != nil {
			return Input{}, "邮箱格式错误"
		}
	}
	return input, ""
}
func truthy(value string) bool { return value == "true" || value == "1" || value == "on" }
func contactID(request *http.Request) (int64, bool) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(request.URL.Path, "/personal/contact/"), "/"), "/")
	if len(parts) != 2 {
		return 0, false
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	return id, err == nil && id > 0
}
func writeJSON(writer http.ResponseWriter, value any) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(writer).Encode(value)
}
