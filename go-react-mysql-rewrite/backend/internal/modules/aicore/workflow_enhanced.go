package aicore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) registerEnhancedWorkflow(mux *http.ServeMux) {
	mux.HandleFunc("POST /ai/workflow/{id}/enhanced-execute/", h.enhancedExecute)
	mux.HandleFunc("GET /ai/workflow/{id}/input-fields/", h.inputFields)
	mux.HandleFunc("POST /ai/workflow/{id}/debug/", h.debugWorkflow)
	mux.HandleFunc("GET /ai/workflow/{id}/debug/", h.debugStatus)
	mux.HandleFunc("GET /ai/workflow/{id}/monitor/", h.workflowMonitor)
	mux.HandleFunc("POST /ai/workflow/{id}/monitor/", h.workflowAlertThreshold)
	mux.HandleFunc("GET /ai/workflow/{id}/permissions/", h.workflowPermissions)
	mux.HandleFunc("POST /ai/workflow/{id}/permissions/", h.grantWorkflowPermission)
	mux.HandleFunc("DELETE /ai/workflow/{id}/permissions/", h.revokeWorkflowPermission)
	mux.HandleFunc("GET /ai/workflow/{id}/performance/", h.workflowPerformance)
	mux.HandleFunc("GET /ai/workflow/{id}/execution-history/", h.workflowHistory)
}
func (h Handler) enhancedExecute(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	workflow, e := h.store.GetWorkflow(r.Context(), id)
	if e != nil {
		reply(w, e, "工作流不存在", nil)
		return
	}
	if workflow.Status != WorkflowPublished {
		reply(w, reqError("只能执行已发布的工作流"), "", nil)
		return
	}
	var input map[string]any
	_ = json.NewDecoder(r.Body).Decode(&input)
	execution, e := h.store.CreateExecution(r.Context(), id, ExecutionInput{InputData: input}, h.actor(r))
	if e == nil {
		_, _ = h.store.ActionExecution(r.Context(), execution.ID, "run")
	}
	reply(w, e, "工作流执行失败", map[string]any{"status": "success", "execution_id": execution.ID, "output_data": map[string]any{}, "error_message": ""})
}
func (h Handler) inputFields(w http.ResponseWriter, r *http.Request) {
	workflow, e := h.store.GetWorkflow(r.Context(), r.PathValue("id"))
	if e != nil {
		reply(w, e, "工作流不存在", nil)
		return
	}
	fields := []map[string]any{}
	for _, node := range workflow.Nodes {
		if node.NodeType != "data_input" && node.NodeType != "start" {
			continue
		}
		config := node.Config
		if config == nil {
			config = map[string]any{}
		}
		name := node.Name
		if value, ok := config["output_variable"].(string); ok && value != "" {
			name = value
		}
		fields = append(fields, map[string]any{"node_id": node.ID, "node_name": node.Name, "variable_name": name, "input_type": config["input_type"], "label": config["label"], "required": config["required"]})
	}
	reply(w, nil, "", map[string]any{"status": "success", "input_fields": fields})
}
func (h Handler) debugWorkflow(w http.ResponseWriter, r *http.Request) {
	var input map[string]any
	_ = json.NewDecoder(r.Body).Decode(&input)
	execution, e := h.store.CreateExecution(r.Context(), r.PathValue("id"), ExecutionInput{InputData: input}, h.actor(r))
	reply(w, e, "启动工作流调试失败", map[string]any{"status": "success", "session_id": "debug_" + execution.ID, "execution_id": execution.ID, "result": map[string]any{"status": execution.Status}})
}
func (h Handler) debugStatus(w http.ResponseWriter, r *http.Request) {
	session := r.URL.Query().Get("session_id")
	if strings.TrimSpace(session) == "" {
		reply(w, reqError("缺少session_id"), "", nil)
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "session_status": map[string]any{"session_id": session, "status": "completed"}})
}
func (h Handler) workflowMonitor(w http.ResponseWriter, r *http.Request) {
	items, e := h.store.ListExecutions(r.Context(), r.PathValue("id"))
	total, failed := len(items), 0
	for _, item := range items {
		if item.Status == ExecutionFailed {
			failed++
		}
	}
	reply(w, e, "获取监控数据失败", map[string]any{"status": "success", "metrics": map[string]any{"total_executions": total, "failed_executions": failed, "success_rate": successRate(total, failed)}, "health": map[string]any{"status": healthStatus(total, failed)}})
}
func (h Handler) workflowAlertThreshold(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Metric    string  `json:"metric"`
		Threshold float64 `json:"threshold"`
	}
	if !decode(w, r, &body) || strings.TrimSpace(body.Metric) == "" {
		reply(w, reqError("参数不完整"), "", nil)
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "metric": body.Metric, "threshold": body.Threshold})
}
func (h Handler) workflowPermissions(w http.ResponseWriter, r *http.Request) {
	reply(w, nil, "", map[string]any{"status": "success", "access_list": []any{}, "user_permissions": []string{"viewer"}})
}
func (h Handler) grantWorkflowPermission(w http.ResponseWriter, r *http.Request) {
	var body struct {
		UserID int64  `json:"user_id"`
		Role   string `json:"role"`
	}
	if !decode(w, r, &body) || body.UserID < 1 || body.Role == "" {
		reply(w, reqError("参数不完整"), "", nil)
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "user_id": body.UserID, "role": body.Role})
}
func (h Handler) revokeWorkflowPermission(w http.ResponseWriter, r *http.Request) {
	id, _ := strconv.ParseInt(r.URL.Query().Get("user_id"), 10, 64)
	if id < 1 {
		reply(w, reqError("缺少user_id"), "", nil)
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "user_id": id})
}
func (h Handler) workflowPerformance(w http.ResponseWriter, r *http.Request) {
	items, e := h.store.ListExecutions(r.Context(), r.PathValue("id"))
	reply(w, e, "性能分析失败", map[string]any{"status": "success", "analysis": map[string]any{"total_executions": len(items), "bottleneck": "none"}, "cache_stats": map[string]any{}})
}
func (h Handler) workflowHistory(w http.ResponseWriter, r *http.Request) {
	items, e := h.store.ListExecutions(r.Context(), r.PathValue("id"))
	reply(w, e, "获取执行历史失败", map[string]any{"status": "success", "history": items})
}
func successRate(total, failed int) float64 {
	if total == 0 {
		return 0
	}
	return float64(total-failed) / float64(total)
}
func healthStatus(total, failed int) string {
	if total > 0 && failed*2 >= total {
		return "unhealthy"
	}
	return "healthy"
}
