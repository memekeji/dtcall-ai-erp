package position

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct {
	store      Store
	authorizer Authorizer
}

type Option func(*Handler)

func WithAuthorizer(authorizer Authorizer) Option {
	return func(handler *Handler) { handler.authorizer = authorizer }
}

func NewHandler(store Store, options ...Option) Handler {
	handler := Handler{store: store}
	for _, option := range options {
		option(&handler)
	}
	return handler
}

func (handler Handler) Register(mux *http.ServeMux) {
	handler.handle(mux, "GET /position/list-data/", "user.view_position", handler.list)
	handler.handle(mux, "GET /position/api/{id}/", "user.view_position", handler.detail)
	handler.handle(mux, "POST /position/add/", "user.add_position", handler.create)
	handler.handle(mux, "POST /position/edit/{id}/", "user.change_position", handler.update)
	handler.handle(mux, "DELETE /position/delete/{id}/", "user.delete_position", handler.delete)
	handler.handle(mux, "POST /position/disable/", "user.toggle_position_status", handler.disable)
	handler.handle(mux, "POST /position/enable/", "user.toggle_position_status", handler.enable)
}

func (handler Handler) handle(mux *http.ServeMux, pattern string, permission string, next http.HandlerFunc) {
	wrapped := http.Handler(next)
	if handler.authorizer != nil {
		wrapped = handler.authorizer.Require(permission, wrapped)
	}
	mux.Handle(pattern, wrapped)
}

func (handler Handler) list(w http.ResponseWriter, r *http.Request) {
	filter := ListFilter{Keyword: strings.TrimSpace(r.URL.Query().Get("keyword")), Page: positiveInt(r.URL.Query().Get("page"), 1), PageSize: positiveInt(r.URL.Query().Get("page_size"), 20)}
	if filter.PageSize > 200 {
		filter.PageSize = 200
	}
	if value := r.URL.Query().Get("status"); value != "" {
		status, err := strconv.Atoi(value)
		if err != nil || (status != 0 && status != 1) {
			writeJSON(w, map[string]any{"code": 1, "msg": "状态参数错误", "count": 0, "data": []any{}})
			return
		}
		filter.Status = &status
	}
	items, count, err := handler.store.List(r.Context(), filter)
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "岗位数据加载失败", "count": 0, "data": []any{}})
		return
	}
	data := make([]map[string]any, 0, len(items))
	for _, item := range items {
		data = append(data, legacyPosition(item, false))
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "", "count": count, "data": data})
}

func (handler Handler) detail(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "岗位不存在", "data": nil})
		return
	}
	item, err := handler.store.Get(r.Context(), id)
	if err != nil {
		message := "获取岗位失败"
		if errors.Is(err, ErrNotFound) {
			message = "岗位不存在"
		}
		writeJSON(w, map[string]any{"code": 1, "msg": message, "data": nil})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "获取成功", "data": legacyPosition(item, true)})
}

func (handler Handler) create(w http.ResponseWriter, r *http.Request) {
	input, errors := parseInput(r)
	if len(errors) > 0 {
		writeJSON(w, map[string]any{"code": 1, "msg": "表单验证失败", "errors": errors})
		return
	}
	if _, err := handler.store.Create(r.Context(), input); err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "岗位创建失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "岗位创建成功"})
}

func (handler Handler) update(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "岗位不存在"})
		return
	}
	input, validationErrors := parseInput(r)
	if len(validationErrors) > 0 {
		writeJSON(w, map[string]any{"code": 1, "msg": "表单验证失败", "errors": validationErrors})
		return
	}
	if err := handler.store.Update(r.Context(), id, input); err != nil {
		writeMutationError(w, err, "岗位信息更新失败")
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "岗位信息更新成功"})
}

func (handler Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "岗位不存在"})
		return
	}
	if err := handler.store.Delete(r.Context(), id); err != nil {
		writeMutationError(w, err, "岗位删除失败")
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "岗位删除成功"})
}

func (handler Handler) disable(w http.ResponseWriter, r *http.Request) {
	handler.changeStatus(w, r, 0, "岗位已禁用")
}
func (handler Handler) enable(w http.ResponseWriter, r *http.Request) {
	handler.changeStatus(w, r, 1, "岗位已启用")
}

func (handler Handler) changeStatus(w http.ResponseWriter, r *http.Request, status int, message string) {
	id, err := strconv.ParseInt(r.FormValue("id"), 10, 64)
	if err != nil || id <= 0 {
		writeJSON(w, map[string]any{"code": 1, "msg": "岗位不存在"})
		return
	}
	if err := handler.store.SetStatus(r.Context(), id, status); err != nil {
		writeMutationError(w, err, "岗位状态更新失败")
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": message})
}

func parseInput(r *http.Request) (PositionInput, []string) {
	input := PositionInput{Title: strings.TrimSpace(r.FormValue("title")), Description: strings.TrimSpace(r.FormValue("desc")), Status: 1}
	errors := []string{}
	if input.Title == "" {
		errors = append(errors, "title: 请输入岗位名称")
	} else if len([]rune(input.Title)) > 50 {
		errors = append(errors, "title: 岗位名称不能超过50个字符")
	}
	if len([]rune(input.Description)) > 255 {
		errors = append(errors, "desc: 岗位描述不能超过255个字符")
	}
	var err error
	input.DepartmentID, err = strconv.ParseInt(r.FormValue("did"), 10, 64)
	if err != nil || input.DepartmentID < 0 {
		errors = append(errors, "did: 部门ID必须为数字")
	}
	if value := r.FormValue("sort"); value != "" {
		input.Sort, err = strconv.Atoi(value)
		if err != nil || input.Sort < 0 {
			errors = append(errors, "sort: 排序必须为非负整数")
		}
	}
	if value := r.FormValue("status"); value != "" {
		input.Status, err = strconv.Atoi(value)
		if err != nil || (input.Status != 0 && input.Status != 1) {
			errors = append(errors, "status: 状态参数错误")
		}
	}
	return input, errors
}

func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}

func positiveInt(value string, fallback int) int {
	parsed, err := strconv.Atoi(value)
	if err != nil || parsed <= 0 {
		return fallback
	}
	return parsed
}

func legacyPosition(item Position, detail bool) map[string]any {
	data := map[string]any{"id": item.ID, "title": item.Title, "status": item.Status, "sort": item.Sort, "desc": item.Description, "create_time": formatTime(item.CreatedAt)}
	if detail {
		data["did"] = item.DepartmentID
	} else {
		data["role"] = nil
		data["hourly_rate"] = 0
	}
	return data
}

func formatTime(value interface{ Format(string) string }) string {
	return value.Format("2006-01-02 15:04:05")
}

func writeMutationError(w http.ResponseWriter, err error, fallback string) {
	if errors.Is(err, ErrNotFound) {
		writeJSON(w, map[string]any{"code": 1, "msg": "岗位不存在"})
		return
	}
	writeJSON(w, map[string]any{"code": 1, "msg": fallback})
}

func writeJSON(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
