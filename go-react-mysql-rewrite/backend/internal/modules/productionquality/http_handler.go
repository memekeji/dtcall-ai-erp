package productionquality

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/quality/", h.list)
	mux.HandleFunc("GET /production/api/quality/summary/", h.summary)
	mux.HandleFunc("POST /production/api/quality/", h.create)
	mux.HandleFunc("PUT /production/api/quality/{id}/", h.update)
	mux.HandleFunc("DELETE /production/api/quality/{id}/", h.delete)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context(), filter(r))
	if err != nil {
		write(w, 1, "获取质量检查失败", []QualityCheck{})
		return
	}
	write(w, 0, "success", items)
}

func (h Handler) summary(w http.ResponseWriter, r *http.Request) {
	summary, err := h.store.Summary(r.Context(), filter(r))
	if err != nil {
		write(w, 1, "获取质量汇总失败", nil)
		return
	}
	write(w, 0, "success", summary)
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	input, ok := parse(r)
	if !ok {
		write(w, 1, "质量检查参数错误", nil)
		return
	}
	id, err := h.store.Create(r.Context(), input)
	if err != nil {
		write(w, 1, "创建质量检查失败", nil)
		return
	}
	write(w, 0, "创建成功", map[string]int64{"id": id})
}

func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	input, ok := parse(r)
	if !valid || !ok || h.store.Update(r.Context(), id, input) != nil {
		write(w, 1, "更新质量检查失败", nil)
		return
	}
	write(w, 0, "更新成功", map[string]int64{"id": id})
}

func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, valid := routeID(r)
	if !valid || h.store.Delete(r.Context(), id) != nil {
		write(w, 1, "删除质量检查失败", nil)
		return
	}
	write(w, 0, "删除成功", nil)
}

func parse(r *http.Request) (Input, bool) {
	var input Input
	if json.NewDecoder(r.Body).Decode(&input) != nil {
		return Input{}, false
	}
	input.DefectDescription = strings.TrimSpace(input.DefectDescription)
	input.ImprovementSuggestion = strings.TrimSpace(input.ImprovementSuggestion)
	if input.TaskID <= 0 || input.CheckQuantity <= 0 || input.QualifiedQuantity < 0 || input.DefectiveQuantity < 0 || input.QualifiedQuantity+input.DefectiveQuantity > input.CheckQuantity || input.Result < 1 || input.Result > 3 || input.CreatedByID < 0 {
		return Input{}, false
	}
	return input, true
}

func filter(r *http.Request) ListFilter {
	query := r.URL.Query()
	taskID, _ := strconv.ParseInt(query.Get("task"), 10, 64)
	result, _ := strconv.Atoi(query.Get("result"))
	if taskID < 0 {
		taskID = 0
	}
	if result < 1 || result > 3 {
		result = 0
	}
	return ListFilter{TaskID: taskID, Result: result}
}

func routeID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}

func write(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
