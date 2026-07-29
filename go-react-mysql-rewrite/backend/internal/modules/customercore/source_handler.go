package customercore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h SourceHandler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /customer/source/list/data/", h.list)
	mux.HandleFunc("POST /customer/source/form/", h.save)
	mux.HandleFunc("POST /customer/source/toggle/{id}/", h.toggle)
	mux.HandleFunc("POST /customer/source/delete/{id}/", h.delete)
}

func (h SourceHandler) list(writer http.ResponseWriter, request *http.Request) {
	items, count, err := h.store.List(request.Context(), strings.TrimSpace(request.URL.Query().Get("search")))
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "获取失败", "count": 0, "data": []Source{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}

func (h SourceHandler) save(writer http.ResponseWriter, request *http.Request) {
	input, message := sourceInput(request)
	if message != "" {
		writeJSON(writer, map[string]any{"code": 1, "msg": message})
		return
	}
	segments := sourceSegments(request)
	if len(segments) == 0 {
		item, err := h.store.Create(request.Context(), input)
		if err != nil {
			writeJSON(writer, map[string]any{"code": 1, "msg": "保存失败"})
			return
		}
		writeJSON(writer, map[string]any{"code": 0, "msg": "保存成功", "data": map[string]int64{"id": item.ID}})
		return
	}
	id, ok := sourceID(segments[0])
	if !ok || len(segments) != 1 || h.store.Update(request.Context(), id, input) != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户来源不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "保存成功"})
}

func (h SourceHandler) toggle(writer http.ResponseWriter, request *http.Request) {
	id, ok := sourceID(request.PathValue("id"))
	if !ok {
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户来源不存在"})
		return
	}
	item, err := h.store.Toggle(request.Context(), id)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户来源不存在"})
		return
	}
	status := "禁用"
	if item.Status == 1 {
		status = "启用"
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "客户来源已" + status, "data": item})
}

func (h SourceHandler) delete(writer http.ResponseWriter, request *http.Request) {
	id, ok := sourceID(request.PathValue("id"))
	if !ok || h.store.Delete(request.Context(), id) != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户来源不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "删除成功"})
}

func sourceInput(request *http.Request) (SourceInput, string) {
	title := strings.TrimSpace(request.FormValue("title"))
	if title == "" {
		return SourceInput{}, "请填写来源名称"
	}
	sort, err := parseOptionalInt(request.FormValue("sort"), 0)
	if err != nil {
		return SourceInput{}, "排序必须是整数"
	}
	status, err := parseOptionalInt(request.FormValue("status"), 1)
	if err != nil || (status != 0 && status != 1) {
		return SourceInput{}, "状态参数错误"
	}
	return SourceInput{Title: title, Sort: sort, Status: status}, ""
}

func parseOptionalInt(value string, fallback int) (int, error) {
	value = strings.TrimSpace(value)
	if value == "" {
		return fallback, nil
	}
	return strconv.Atoi(value)
}

func sourceSegments(request *http.Request) []string {
	value := strings.Trim(strings.TrimPrefix(request.URL.Path, "/customer/source/form/"), "/")
	if value == "" {
		return nil
	}
	return strings.Split(value, "/")
}

func sourceID(value string) (int64, bool) {
	id, err := strconv.ParseInt(value, 10, 64)
	return id, err == nil && id > 0
}

func writeJSON(writer http.ResponseWriter, value any) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(writer).Encode(value)
}
