package approvaltype

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /approval/approval_type/", h.list)
	mux.HandleFunc("POST /approval/approval_type/", h.mutate)
	mux.HandleFunc("POST /approval/delete/approvaltype/", h.delete)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Page: positive(r.URL.Query().Get("page"), 1), Limit: positive(r.URL.Query().Get("limit"), 20)}
	items, count, err := h.store.List(r.Context(), filter)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "审批类型加载失败", "data": []Type{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/approval/approval_type/"), "/"), "/")
	input, message := parse(r)
	if message != "" {
		output(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if len(parts) == 1 && parts[0] == "add" {
		item, err := h.store.Create(r.Context(), input)
		if err != nil {
			output(w, map[string]any{"code": 1, "msg": "审批类型保存失败"})
			return
		}
		output(w, map[string]any{"code": 0, "msg": "审批类型保存成功！", "data": map[string]any{"id": item.ID}})
		return
	}
	if len(parts) == 2 && parts[1] == "edit" {
		id, err := strconv.ParseInt(parts[0], 10, 64)
		if err == nil && id > 0 && h.store.Update(r.Context(), id, input) == nil {
			output(w, map[string]any{"code": 0, "msg": "审批类型保存成功！"})
			return
		}
	}
	output(w, map[string]any{"code": 1, "msg": "审批类型不存在"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(strings.Trim(strings.TrimPrefix(r.URL.Path, "/approval/delete/approvaltype/"), "/"), 10, 64)
	if err != nil || id < 1 || h.store.Delete(r.Context(), id) != nil {
		output(w, map[string]any{"success": false, "message": "删除失败"})
		return
	}
	output(w, map[string]any{"success": true, "message": "删除成功"})
}
func parse(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	sort, err := strconv.Atoi(r.FormValue("sort_order"))
	if r.FormValue("sort_order") == "" {
		sort = 0
		err = nil
	}
	input := Input{Name: strings.TrimSpace(r.FormValue("name")), Description: strings.TrimSpace(r.FormValue("description")), Icon: strings.TrimSpace(r.FormValue("icon")), SortOrder: sort, Active: r.FormValue("is_active") == "true" || r.FormValue("is_active") == "1" || r.FormValue("is_active") == "on"}
	if input.Name == "" || err != nil {
		return Input{}, "表单验证失败"
	}
	return input, ""
}
func positive(raw string, fallback int) int {
	value, err := strconv.Atoi(raw)
	if err != nil || value < 1 {
		return fallback
	}
	return value
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
