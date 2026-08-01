package productiondatapipeline

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/api/data-sources/", h.listSources)
	mux.HandleFunc("POST /production/api/data-sources/", h.createSource)
	mux.HandleFunc("GET /production/api/data-sources/{id}/", h.getSource)
	mux.HandleFunc("PUT /production/api/data-sources/{id}/", h.updateSource)
	mux.HandleFunc("DELETE /production/api/data-sources/{id}/", h.deleteSource)
	mux.HandleFunc("POST /production/api/data-sources/{id}/test/", h.testSource)
	mux.HandleFunc("POST /production/api/data-sources/{id}/collect/", h.collectSource)
	mux.HandleFunc("GET /production/api/data-mappings/", h.listMappings)
	mux.HandleFunc("POST /production/api/data-mappings/", h.createMapping)
	mux.HandleFunc("PUT /production/api/data-mappings/{id}/", h.updateMapping)
	mux.HandleFunc("DELETE /production/api/data-mappings/{id}/", h.deleteMapping)
	mux.HandleFunc("PATCH /production/api/data-mappings/{id}/sort/", h.updateMappingSort)
	mux.HandleFunc("GET /production/api/data-collection-records/", h.listRecords)
	mux.HandleFunc("GET /production/api/data-collection-records/{id}/", h.getRecord)
	mux.HandleFunc("GET /production/api/production-data-points/", h.listPoints)
	mux.HandleFunc("GET /production/api/data-collection-tasks/", h.listTasks)
	mux.HandleFunc("POST /production/api/data-collection-tasks/", h.createTask)
	mux.HandleFunc("PUT /production/api/data-collection-tasks/{id}/", h.updateTask)
	mux.HandleFunc("DELETE /production/api/data-collection-tasks/{id}/", h.deleteTask)
	mux.HandleFunc("POST /production/api/data-collection-tasks/{id}/trigger/", h.triggerTask)
}
func (h Handler) listSources(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListSources(r.Context())
	respond(w, e, "数据源加载失败", v)
}
func (h Handler) getSource(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok {
		fail(w, "数据源不存在")
		return
	}
	v, e := h.store.GetSource(r.Context(), id)
	respond(w, e, "数据源加载失败", v)
}
func (h Handler) createSource(w http.ResponseWriter, r *http.Request) {
	v, ok := sourceInput(r)
	if !ok {
		fail(w, "数据源参数错误")
		return
	}
	id, e := h.store.CreateSource(r.Context(), v)
	createRespond(w, e, "创建数据源失败", id)
}
func (h Handler) updateSource(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	v, ok := sourceInput(r)
	if !valid || !ok || h.store.UpdateSource(r.Context(), id, v) != nil {
		fail(w, "更新数据源失败")
		return
	}
	success(w, "更新成功", map[string]int64{"id": id})
}
func (h Handler) deleteSource(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok || h.store.DeleteSource(r.Context(), id) != nil {
		fail(w, "删除数据源失败")
		return
	}
	success(w, "删除成功", nil)
}
func (h Handler) testSource(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok {
		fail(w, "测试数据源失败")
		return
	}
	v, e := h.store.TestSource(r.Context(), id)
	respond(w, e, "测试数据源失败", v)
}
func (h Handler) collectSource(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok {
		fail(w, "手动采集失败")
		return
	}
	v, e := h.store.CollectSource(r.Context(), id)
	respond(w, e, "手动采集失败", v)
}
func (h Handler) listMappings(w http.ResponseWriter, r *http.Request) {
	source, _ := strconv.ParseInt(r.URL.Query().Get("data_source_id"), 10, 64)
	v, e := h.store.ListMappings(r.Context(), source)
	respond(w, e, "数据映射加载失败", v)
}
func (h Handler) createMapping(w http.ResponseWriter, r *http.Request) {
	v, ok := mappingInput(r)
	if !ok {
		fail(w, "数据映射参数错误")
		return
	}
	id, e := h.store.CreateMapping(r.Context(), v)
	createRespond(w, e, "创建数据映射失败", id)
}
func (h Handler) updateMapping(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	v, ok := mappingInput(r)
	if !valid || !ok || h.store.UpdateMapping(r.Context(), id, v) != nil {
		fail(w, "更新数据映射失败")
		return
	}
	success(w, "更新成功", map[string]int64{"id": id})
}
func (h Handler) deleteMapping(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok || h.store.DeleteMapping(r.Context(), id) != nil {
		fail(w, "删除数据映射失败")
		return
	}
	success(w, "删除成功", nil)
}
func (h Handler) updateMappingSort(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	var body struct {
		Sort int `json:"sort"`
	}
	if !ok || json.NewDecoder(r.Body).Decode(&body) != nil || h.store.UpdateMappingSort(r.Context(), id, body.Sort) != nil {
		fail(w, "排序更新失败")
		return
	}
	success(w, "排序更新成功", nil)
}
func (h Handler) listRecords(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListRecords(r.Context(), strings.TrimSpace(r.URL.Query().Get("status")))
	respond(w, e, "采集记录加载失败", v)
}
func (h Handler) getRecord(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok {
		fail(w, "采集记录不存在")
		return
	}
	v, e := h.store.GetRecord(r.Context(), id)
	respond(w, e, "采集记录加载失败", v)
}
func (h Handler) listPoints(w http.ResponseWriter, r *http.Request) {
	equipment, _ := strconv.ParseInt(r.URL.Query().Get("equipment_id"), 10, 64)
	source, _ := strconv.ParseInt(r.URL.Query().Get("data_source_id"), 10, 64)
	v, e := h.store.ListPoints(r.Context(), equipment, source)
	respond(w, e, "生产数据点加载失败", v)
}
func (h Handler) listTasks(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListTasks(r.Context(), strings.TrimSpace(r.URL.Query().Get("status")))
	respond(w, e, "采集任务加载失败", v)
}
func (h Handler) createTask(w http.ResponseWriter, r *http.Request) {
	v, ok := taskInput(r)
	if !ok {
		fail(w, "采集任务参数错误")
		return
	}
	id, e := h.store.CreateTask(r.Context(), v)
	createRespond(w, e, "创建采集任务失败", id)
}
func (h Handler) updateTask(w http.ResponseWriter, r *http.Request) {
	id, valid := idOf(r)
	v, ok := taskInput(r)
	if !valid || !ok || h.store.UpdateTask(r.Context(), id, v) != nil {
		fail(w, "更新采集任务失败")
		return
	}
	success(w, "更新成功", map[string]int64{"id": id})
}
func (h Handler) deleteTask(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok || h.store.DeleteTask(r.Context(), id) != nil {
		fail(w, "删除采集任务失败")
		return
	}
	success(w, "删除成功", nil)
}
func (h Handler) triggerTask(w http.ResponseWriter, r *http.Request) {
	id, ok := idOf(r)
	if !ok {
		fail(w, "触发采集任务失败")
		return
	}
	v, e := h.store.TriggerTask(r.Context(), id)
	respond(w, e, "触发采集任务失败", v)
}
func sourceInput(r *http.Request) (SourceInput, bool) {
	var v SourceInput
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return v, false
	}
	v.Name = strings.TrimSpace(v.Name)
	v.Code = strings.TrimSpace(v.Code)
	v.SourceType = strings.TrimSpace(v.SourceType)
	v.AuthType = strings.TrimSpace(v.AuthType)
	v.RequestMethod = strings.ToUpper(strings.TrimSpace(v.RequestMethod))
	if v.AuthType == "" {
		v.AuthType = "none"
	}
	if v.RequestMethod == "" {
		v.RequestMethod = "GET"
	}
	if v.Timeout == 0 {
		v.Timeout = 30
	}
	if v.RetryCount == 0 {
		v.RetryCount = 3
	}
	if v.CollectionInterval == 0 {
		v.CollectionInterval = 60
	}
	return v, v.Name != "" && v.Code != "" && oneOf(v.SourceType, "api", "iot", "database", "file", "mqtt", "modbus", "opcua", "custom") && v.Timeout > 0 && v.RetryCount >= 0 && v.CollectionInterval > 0
}
func mappingInput(r *http.Request) (MappingInput, bool) {
	var v MappingInput
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return v, false
	}
	v.Name = strings.TrimSpace(v.Name)
	v.SourcePath = strings.TrimSpace(v.SourcePath)
	v.FieldType = strings.TrimSpace(v.FieldType)
	v.TransformType = strings.TrimSpace(v.TransformType)
	if v.TransformType == "" {
		v.TransformType = "none"
	}
	return v, v.DataSourceID > 0 && v.Name != "" && v.SourcePath != "" && oneOf(v.FieldType, "string", "integer", "float", "boolean", "datetime", "json", "array") && oneOf(v.TransformType, "none", "multiply", "divide", "add", "subtract", "round", "format", "regex", "custom") && (v.MinValue == nil || v.MaxValue == nil || *v.MinValue <= *v.MaxValue)
}
func taskInput(r *http.Request) (TaskInput, bool) {
	var v TaskInput
	if json.NewDecoder(r.Body).Decode(&v) != nil {
		return v, false
	}
	v.Name = strings.TrimSpace(v.Name)
	v.TaskType = strings.TrimSpace(v.TaskType)
	if v.MaxRetries == 0 {
		v.MaxRetries = 3
	}
	if v.TimeoutSeconds == 0 {
		v.TimeoutSeconds = 300
	}
	if len(v.SourceIDs) == 0 {
		return v, false
	}
	seen := map[int64]bool{}
	for _, id := range v.SourceIDs {
		if id < 1 || seen[id] {
			return v, false
		}
		seen[id] = true
	}
	if v.TaskType == "scheduled" && v.IntervalSeconds == nil && strings.TrimSpace(v.CronExpression) == "" {
		return v, false
	}
	return v, v.Name != "" && oneOf(v.TaskType, "scheduled", "manual", "event", "continuous") && v.MaxRetries >= 0 && v.TimeoutSeconds > 0
}
func oneOf(value string, allowed ...string) bool {
	for _, v := range allowed {
		if value == v {
			return true
		}
	}
	return false
}
func idOf(r *http.Request) (int64, bool) {
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, e == nil && id > 0
}
func respond(w http.ResponseWriter, err error, msg string, data any) {
	if err != nil {
		fail(w, msg)
		return
	}
	success(w, "success", data)
}
func createRespond(w http.ResponseWriter, err error, msg string, id int64) {
	if err != nil {
		fail(w, msg)
		return
	}
	success(w, "创建成功", map[string]int64{"id": id})
}
func fail(w http.ResponseWriter, msg string) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(http.StatusBadRequest)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": 1, "msg": msg, "data": nil})
}
func success(w http.ResponseWriter, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": 0, "msg": msg, "data": data})
}
