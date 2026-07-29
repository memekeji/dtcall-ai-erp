package customercore

import (
	"net/http"
	"strings"
)

func (h GradeHandler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /customer/grade/list/data/", h.list)
	mux.HandleFunc("POST /customer/grade/form/", h.save)
	mux.HandleFunc("POST /customer/grade/toggle/{id}/", h.toggle)
	mux.HandleFunc("POST /customer/grade/delete/{id}/", h.delete)
}

func (h GradeHandler) list(writer http.ResponseWriter, request *http.Request) {
	items, count, err := h.store.List(request.Context(), strings.TrimSpace(request.URL.Query().Get("search")))
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "获取失败", "count": 0, "data": []Grade{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}

func (h GradeHandler) save(writer http.ResponseWriter, request *http.Request) {
	input, message := sourceInput(request)
	if message != "" {
		writeJSON(writer, map[string]any{"code": 1, "msg": message})
		return
	}
	segments := gradeSegments(request)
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
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户等级不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "保存成功"})
}

func (h GradeHandler) toggle(writer http.ResponseWriter, request *http.Request) {
	id, ok := sourceID(request.PathValue("id"))
	if !ok {
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户等级不存在"})
		return
	}
	item, err := h.store.Toggle(request.Context(), id)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户等级不存在"})
		return
	}
	status := "禁用"
	if item.Status == 1 {
		status = "启用"
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "客户等级已" + status, "data": item})
}

func (h GradeHandler) delete(writer http.ResponseWriter, request *http.Request) {
	id, ok := sourceID(request.PathValue("id"))
	if !ok || h.store.Delete(request.Context(), id) != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "客户等级不存在"})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "删除成功"})
}

func gradeSegments(request *http.Request) []string {
	value := strings.Trim(strings.TrimPrefix(request.URL.Path, "/customer/grade/form/"), "/")
	if value == "" {
		return nil
	}
	return strings.Split(value, "/")
}
