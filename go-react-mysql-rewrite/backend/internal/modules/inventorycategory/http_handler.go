package inventorycategory

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /inventory/api/category/", h.list)
	mux.HandleFunc("POST /inventory/api/category/", h.create)
	mux.HandleFunc("GET /inventory/api/category/{id}/", h.detail)
	mux.HandleFunc("PUT /inventory/api/category/{id}/", h.update)
	mux.HandleFunc("DELETE /inventory/api/category/{id}/", h.delete)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "获取类别失败", "data": []Category{}, "count": 0})
		return
	}
	output := make([]Category, len(items))
	for index, item := range items {
		output[index] = item
		output[index].StatusDisplay = statusDisplay(item.Status)
		output[index].CategoryType = categoryTypeDisplay(item.CategoryType)
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "success", "data": output, "count": len(output)})
}

func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	id, ok := categoryID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "类别不存在", "data": nil})
		return
	}
	item, err := h.store.Get(r.Context(), id)
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "类别不存在", "data": nil})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "success", "data": item})
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	input, message := parseInput(r)
	if message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), input)
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "创建失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "创建成功", "data": map[string]int64{"id": item.ID}})
}

func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, ok := categoryID(r)
	input, message := parseInput(r)
	if !ok || message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": "类别参数错误"})
		return
	}
	if input.ParentID == id {
		writeJSON(w, map[string]any{"code": 1, "msg": "上级类别不能是当前类别"})
		return
	}
	if err := h.store.Update(r.Context(), id, input); err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "更新失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "更新成功", "data": map[string]int64{"id": id}})
}

func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, ok := categoryID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "类别不存在"})
		return
	}
	err := h.store.Delete(r.Context(), id)
	switch {
	case err == nil:
		writeJSON(w, map[string]any{"code": 0, "msg": "删除成功"})
	case errors.Is(err, ErrHasChildren):
		writeJSON(w, map[string]any{"code": 1, "msg": "该类别下有子类别，无法删除"})
	case errors.Is(err, ErrHasItems):
		writeJSON(w, map[string]any{"code": 1, "msg": "该类别下有物料，无法删除"})
	default:
		writeJSON(w, map[string]any{"code": 1, "msg": "删除失败"})
	}
}

func parseInput(r *http.Request) (Input, string) {
	var raw struct {
		Name         string `json:"name"`
		Code         string `json:"code"`
		CategoryType string `json:"category_type"`
		ParentID     int64  `json:"parent_id"`
		Description  string `json:"description"`
		Status       *int   `json:"status"`
		Sort         int    `json:"sort"`
	}
	if err := json.NewDecoder(r.Body).Decode(&raw); err != nil {
		return Input{}, "请求数据格式错误"
	}
	input := Input{Name: strings.TrimSpace(raw.Name), Code: strings.TrimSpace(raw.Code), CategoryType: raw.CategoryType, ParentID: raw.ParentID, Description: strings.TrimSpace(raw.Description), Sort: raw.Sort, Status: 1}
	if raw.Status != nil {
		input.Status = *raw.Status
	}
	if input.Name == "" || input.Code == "" {
		return Input{}, "类别名称和编码不能为空"
	}
	if !validType(input.CategoryType) || (input.Status != 0 && input.Status != 1) || input.ParentID < 0 {
		return Input{}, "类别参数错误"
	}
	return input, ""
}

func validType(value string) bool {
	return map[string]bool{"material": true, "product": true, "semi": true, "pack": true, "consumable": true, "other": true}[value]
}
func categoryID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func statusDisplay(status int) string {
	if status == 1 {
		return "启用"
	}
	return "禁用"
}
func categoryTypeDisplay(value string) string {
	return map[string]string{"material": "原材料", "product": "产成品", "semi": "半成品", "pack": "包装物", "consumable": "消耗品", "other": "其他"}[value]
}
func writeJSON(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
