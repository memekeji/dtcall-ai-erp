package productiondata

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/data/", h.listCollections)
	mux.HandleFunc("POST /production/api/data/", h.createCollection)
	mux.HandleFunc("PUT /production/api/data/{id}/", h.updateCollection)
	mux.HandleFunc("DELETE /production/api/data/{id}/", h.deleteCollection)
	mux.HandleFunc("GET /production/api/sop/", h.listSOPs)
	mux.HandleFunc("POST /production/api/sop/", h.createSOP)
	mux.HandleFunc("PUT /production/api/sop/{id}/", h.updateSOP)
	mux.HandleFunc("DELETE /production/api/sop/{id}/", h.deleteSOP)
	mux.HandleFunc("POST /production/api/sop/{id}/copy/", h.copySOP)
}
func (h Handler) listCollections(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.ListCollections(r.Context())
	if err != nil {
		write(w, 1, "获取数据采集失败", []Collection{})
		return
	}
	write(w, 0, "success", values)
}
func (h Handler) createCollection(w http.ResponseWriter, r *http.Request) {
	value, ok := parseCollection(r)
	if !ok {
		write(w, 1, "数据采集参数错误", nil)
		return
	}
	id, err := h.store.CreateCollection(r.Context(), value)
	if err != nil {
		write(w, 1, "创建数据采集失败", nil)
		return
	}
	write(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) updateCollection(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	value, ok := parseCollection(r)
	if !valid || !ok || h.store.UpdateCollection(r.Context(), id, value) != nil {
		write(w, 1, "更新数据采集失败", nil)
		return
	}
	write(w, 0, "更新成功", nil)
}
func (h Handler) deleteCollection(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	if !valid || h.store.DeleteCollection(r.Context(), id) != nil {
		write(w, 1, "删除数据采集失败", nil)
		return
	}
	write(w, 0, "删除成功", nil)
}
func (h Handler) listSOPs(w http.ResponseWriter, r *http.Request) {
	values, err := h.store.ListSOPs(r.Context())
	if err != nil {
		write(w, 1, "获取SOP失败", []SOP{})
		return
	}
	write(w, 0, "success", values)
}
func (h Handler) createSOP(w http.ResponseWriter, r *http.Request) {
	value, ok := parseSOP(r)
	if !ok {
		write(w, 1, "SOP参数错误", nil)
		return
	}
	id, err := h.store.CreateSOP(r.Context(), value)
	if err != nil {
		write(w, 1, "创建SOP失败", nil)
		return
	}
	write(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) updateSOP(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	value, ok := parseSOP(r)
	if !valid || !ok || h.store.UpdateSOP(r.Context(), id, value) != nil {
		write(w, 1, "更新SOP失败", nil)
		return
	}
	write(w, 0, "更新成功", nil)
}
func (h Handler) deleteSOP(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	if !valid || h.store.DeleteSOP(r.Context(), id) != nil {
		write(w, 1, "删除SOP失败", nil)
		return
	}
	write(w, 0, "删除成功", nil)
}
func (h Handler) copySOP(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	if !valid {
		write(w, 1, "复制SOP失败", nil)
		return
	}
	copied, err := h.store.CopySOP(r.Context(), id)
	if err != nil {
		write(w, 1, "复制SOP失败", nil)
		return
	}
	write(w, 0, "复制成功", map[string]int64{"id": copied})
}
func parseCollection(r *http.Request) (CollectionInput, bool) {
	var v CollectionInput
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return v, false
	}
	v.ParameterName, v.Unit, v.CollectTime = strings.TrimSpace(v.ParameterName), strings.TrimSpace(v.Unit), strings.TrimSpace(v.CollectTime)
	if v.TaskID <= 0 || v.EquipmentID <= 0 || v.ParameterName == "" || v.Unit == "" || (v.StandardMin != nil && v.StandardMax != nil && *v.StandardMin > *v.StandardMax) {
		return v, false
	}
	if v.CollectTime != "" {
		normalized, ok := normalizeCollectTime(v.CollectTime)
		if !ok {
			return v, false
		}
		v.CollectTime = normalized
	}
	v.IsNormal = (v.StandardMin == nil || v.ParameterValue >= *v.StandardMin) && (v.StandardMax == nil || v.ParameterValue <= *v.StandardMax)
	return v, true
}
func normalizeCollectTime(value string) (string, bool) {
	for _, layout := range []string{time.RFC3339, "2006-01-02T15:04:05", "2006-01-02T15:04"} {
		parsed, err := time.ParseInLocation(layout, value, time.Local)
		if err == nil {
			return parsed.Format("2006-01-02 15:04:05"), true
		}
	}
	return "", false
}
func parseSOP(r *http.Request) (SOPInput, bool) {
	var v SOPInput
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return v, false
	}
	v.Name, v.Code, v.Version, v.Content, v.SafetyRequirements, v.QualityStandards, v.ToolsRequired, v.FilePath = strings.TrimSpace(v.Name), strings.TrimSpace(v.Code), strings.TrimSpace(v.Version), strings.TrimSpace(v.Content), strings.TrimSpace(v.SafetyRequirements), strings.TrimSpace(v.QualityStandards), strings.TrimSpace(v.ToolsRequired), strings.TrimSpace(v.FilePath)
	if v.Version == "" {
		v.Version = "1.0"
	}
	return v, v.Name != "" && v.Code != "" && v.ProcedureID > 0 && v.Content != ""
}
func idOf(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func write(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
