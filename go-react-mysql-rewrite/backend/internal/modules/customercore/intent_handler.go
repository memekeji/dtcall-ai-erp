package customercore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h IntentHandler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /customer/intent/list/data/", h.list)
	mux.HandleFunc("POST /customer/intent/form/", h.save)
	mux.HandleFunc("POST /customer/intent/toggle/{id}/", h.toggle)
	mux.HandleFunc("POST /customer/intent/delete/{id}/", h.delete)
	mux.HandleFunc("POST /customer/intent/update-sort/{id}/", h.updateSort)
	mux.HandleFunc("POST /customer/intent/batch-update-sort/", h.batchUpdateSort)
}
func (h IntentHandler) list(w http.ResponseWriter, r *http.Request) {
	items, count, err := h.store.List(r.Context(), strings.TrimSpace(r.URL.Query().Get("search")))
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "获取失败", "count": 0, "data": []Intent{}})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}
func (h IntentHandler) save(w http.ResponseWriter, r *http.Request) {
	input, message := intentInput(r)
	if message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": message})
		return
	}
	segments := intentSegments(r)
	if len(segments) == 0 {
		item, err := h.store.Create(r.Context(), input)
		if err != nil {
			writeJSON(w, map[string]any{"code": 1, "msg": "保存失败"})
			return
		}
		writeJSON(w, map[string]any{"code": 0, "msg": "保存成功", "data": map[string]int64{"id": item.ID}})
		return
	}
	id, ok := sourceID(segments[0])
	if !ok || len(segments) != 1 || h.store.Update(r.Context(), id, input) != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "客户意向不存在"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "保存成功"})
}
func (h IntentHandler) toggle(w http.ResponseWriter, r *http.Request) {
	id, ok := sourceID(r.PathValue("id"))
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "客户意向不存在"})
		return
	}
	item, err := h.store.Toggle(r.Context(), id)
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "客户意向不存在"})
		return
	}
	text := "禁用"
	if item.Status == 1 {
		text = "启用"
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "客户意向已" + text, "data": item})
}
func (h IntentHandler) delete(w http.ResponseWriter, r *http.Request) {
	id, ok := sourceID(r.PathValue("id"))
	if !ok || h.store.Delete(r.Context(), id) != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "客户意向不存在"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "删除成功"})
}
func (h IntentHandler) updateSort(w http.ResponseWriter, r *http.Request) {
	id, ok := sourceID(r.PathValue("id"))
	sort, err := strconv.Atoi(strings.TrimSpace(r.FormValue("sort")))
	if !ok || err != nil || h.store.UpdateSort(r.Context(), SortUpdate{ID: id, Sort: sort}) != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "排序更新失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "排序更新成功"})
}
func (h IntentHandler) batchUpdateSort(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Intents []SortUpdate `json:"intents"`
	}
	if json.NewDecoder(r.Body).Decode(&body) != nil || len(body.Intents) == 0 || h.store.BatchUpdateSort(r.Context(), body.Intents) != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "排序更新失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "排序更新成功"})
}
func intentInput(r *http.Request) (IntentInput, string) {
	name := strings.TrimSpace(r.FormValue("name"))
	if name == "" {
		return IntentInput{}, "请填写意向名称"
	}
	sort, err := parseOptionalInt(r.FormValue("sort"), 0)
	if err != nil {
		return IntentInput{}, "排序必须是整数"
	}
	status, err := parseOptionalInt(r.FormValue("status"), 1)
	if err != nil || (status != 0 && status != 1) {
		return IntentInput{}, "状态参数错误"
	}
	return IntentInput{Name: name, Sort: sort, Status: status}, ""
}
func intentSegments(r *http.Request) []string {
	value := strings.Trim(strings.TrimPrefix(r.URL.Path, "/customer/intent/form/"), "/")
	if value == "" {
		return nil
	}
	return strings.Split(value, "/")
}
