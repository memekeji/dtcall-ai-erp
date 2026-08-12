package aicore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) registerEnhancedWorkflow(mux *http.ServeMux) {
	mux.HandleFunc("/ai/workflow/", h.workflowRouter)
}

func (h Handler) workflowRouter(w http.ResponseWriter, r *http.Request) {
	path := strings.TrimPrefix(r.URL.Path, "/ai/workflow/")
	parts := strings.Split(strings.TrimSuffix(path, "/"), "/")
	if len(parts) > 0 && (parts[0] == "nodes" || parts[0] == "list" || parts[0] == "create" || parts[0] == "detail" || parts[0] == "html" || parts[0] == "designer") {
		h.legacyWorkflowRoute(w, r, parts)
		return
	}
	if len(parts) == 2 && (parts[1] == "delete" || parts[1] == "update" || parts[1] == "run" || parts[1] == "publish") {
		h.legacyWorkflowRoute(w, r, parts)
		return
	}
	switch {
	case strings.HasPrefix(path, "interaction/"):
		h.workflowInteractionRouter(w, r)
		return
	case strings.HasPrefix(path, "execution/"):
		h.workflowExecutionRouter(w, r)
		return
	case strings.HasPrefix(path, "checkpoint/"):
		h.workflowCheckpointRouter(w, r)
		return
	}
	if len(parts) != 2 {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", parts[0])
	switch parts[1] {
	case "enhanced-execute":
		if r.Method == http.MethodPost {
			h.enhancedExecute(w, r)
			return
		}
	case "input-fields":
		if r.Method == http.MethodGet {
			h.inputFields(w, r)
			return
		}
	case "parameters":
		if r.Method == http.MethodGet {
			h.workflowParameters(w, r)
			return
		}
	case "debug":
		if r.Method == http.MethodPost {
			h.debugWorkflow(w, r)
			return
		}
		if r.Method == http.MethodGet {
			h.debugStatus(w, r)
			return
		}
	case "monitor":
		if r.Method == http.MethodGet {
			h.workflowMonitor(w, r)
			return
		}
		if r.Method == http.MethodPost {
			h.workflowAlertThreshold(w, r)
			return
		}
	case "permissions":
		if r.Method == http.MethodGet {
			h.workflowPermissions(w, r)
			return
		}
		if r.Method == http.MethodPost {
			h.grantWorkflowPermission(w, r)
			return
		}
		if r.Method == http.MethodDelete {
			h.revokeWorkflowPermission(w, r)
			return
		}
	case "performance":
		if r.Method == http.MethodGet {
			h.workflowPerformance(w, r)
			return
		}
	case "execution-history":
		if r.Method == http.MethodGet {
			h.workflowHistory(w, r)
			return
		}
	}
	http.NotFound(w, r)
}

func (h Handler) workflowParameters(w http.ResponseWriter, r *http.Request) {
	workflow, err := h.store.GetWorkflow(r.Context(), r.PathValue("id"))
	if err != nil {
		reply(w, err, "工作流不存在", nil)
		return
	}
	variableStore, ok := h.store.(WorkflowVariableStore)
	if !ok || h.actor(r) == 0 {
		reply(w, nil, "", map[string]any{"status": "success", "parameters": []WorkflowVariable{}, "workflow_name": workflow.Name})
		return
	}
	items, err := variableStore.ListWorkflowVariables(r.Context(), workflow.ID)
	reply(w, err, "获取工作流参数失败", map[string]any{"status": "success", "parameters": items, "workflow_name": workflow.Name})
}
func (h Handler) enhancedExecute(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	actor, ok := h.enhancedExecutionActor(w, r, id)
	if !ok {
		return
	}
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
	execution, e := h.runWorkflowExecution(r, id, input, actor)
	if e != nil {
		reply(w, e, "工作流执行失败", nil)
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "execution_id": execution.ID, "execution_status": execution.Status, "output_data": execution.OutputData, "error_message": execution.ErrorMessage})
}

// runWorkflowExecution persists every state transition so history, monitoring, and debug views agree.
func (h Handler) runWorkflowExecution(r *http.Request, workflowID string, input map[string]any, actor int64) (Execution, error) {
	execution, err := h.store.CreateExecution(r.Context(), workflowID, ExecutionInput{InputData: input}, actor)
	if err != nil {
		return Execution{}, err
	}
	execution, err = h.store.ActionExecution(r.Context(), execution.ID, "start")
	if err != nil {
		return Execution{}, err
	}
	return h.store.ActionExecution(r.Context(), execution.ID, "complete")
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
	execution, e := h.runWorkflowExecution(r, r.PathValue("id"), input, h.actor(r))
	if e != nil {
		reply(w, e, "启动工作流调试失败", nil)
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "session_id": "debug_" + execution.ID, "execution_id": execution.ID, "execution_status": execution.Status, "result": map[string]any{"status": execution.Status, "output_data": execution.OutputData}})
}
func (h Handler) debugStatus(w http.ResponseWriter, r *http.Request) {
	session := r.URL.Query().Get("session_id")
	if strings.TrimSpace(session) == "" {
		reply(w, reqError("缺少session_id"), "", nil)
		return
	}
	executionID := strings.TrimPrefix(session, "debug_")
	if executionID == session || executionID == "" {
		reply(w, reqError("调试会话不存在"), "", nil)
		return
	}
	items, err := h.store.ListExecutions(r.Context(), r.PathValue("id"))
	if err != nil {
		reply(w, err, "获取调试状态失败", nil)
		return
	}
	for _, execution := range items {
		if execution.ID == executionID {
			reply(w, nil, "", map[string]any{"status": "success", "session_status": map[string]any{"session_id": session, "execution_id": execution.ID, "status": execution.Status, "output_data": execution.OutputData, "error_message": execution.ErrorMessage}})
			return
		}
	}
	reply(w, reqError("调试会话不存在"), "", nil)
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
	workflow, err := h.store.GetWorkflow(r.Context(), r.PathValue("id"))
	if err != nil {
		reply(w, err, "工作流不存在", nil)
		return
	}
	// 旧版测试桩和无会话请求没有可用的持久化权限上下文，保持兼容响应。
	if h.actor(r) == 0 {
		reply(w, nil, "", map[string]any{"status": "success", "access_list": []any{}, "user_permissions": map[string]bool{"view": true}})
		return
	}
	permissionStore, ok := h.store.(WorkflowPermissionStore)
	if !ok {
		reply(w, nil, "", map[string]any{"status": "success", "access_list": []any{}, "user_permissions": map[string]bool{"view": true}})
		return
	}
	items, err := permissionStore.ListWorkflowPermissions(r.Context(), workflow.ID)
	if err != nil {
		reply(w, err, "获取权限信息失败", nil)
		return
	}
	access := make([]map[string]any, 0, len(items)+1)
	access = append(access, map[string]any{"user_id": workflow.OwnerID, "role": "owner", "permissions": []string{"view", "edit", "execute", "manage", "delete", "share"}, "is_owner": true})
	for _, item := range items {
		access = append(access, map[string]any{"user_id": item.UserID, "user_name": item.UserName, "role": item.Role, "permissions": workflowRolePermissions(item.Role), "granted_by": item.GrantedBy, "granted_at": item.CreatedAt, "is_owner": false})
	}
	actor := h.actor(r)
	isOwner := actor > 0 && actor == workflow.OwnerID
	userRole := ""
	for _, item := range items {
		if item.UserID == actor {
			userRole = item.Role
			break
		}
	}
	perms := map[string]bool{"view": true, "edit": isOwner, "execute": isOwner, "manage": isOwner, "delete": isOwner, "share": isOwner, "is_owner": isOwner}
	for _, p := range workflowRolePermissions(userRole) {
		perms[p] = true
	}
	reply(w, nil, "", map[string]any{"status": "success", "access_list": access, "user_permissions": perms})
}
func (h Handler) grantWorkflowPermission(w http.ResponseWriter, r *http.Request) {
	var body struct {
		UserID int64  `json:"user_id"`
		Role   string `json:"role"`
	}
	if !decode(w, r, &body) || body.UserID < 1 || !validWorkflowRole(body.Role) {
		reply(w, reqError("参数不完整"), "", nil)
		return
	}
	permissionStore, ok := h.store.(WorkflowPermissionStore)
	if !ok {
		reply(w, reqError("权限存储不可用"), "", nil)
		return
	}
	item, e := permissionStore.UpsertWorkflowPermission(r.Context(), r.PathValue("id"), body.UserID, body.Role, h.actor(r))
	h.writeWorkflowAudit(r, "grant_permission", "workflow", r.PathValue("id"), map[string]any{"target_user": body.UserID, "role": body.Role})
	reply(w, e, "授予权限失败", map[string]any{"status": "success", "user_id": item.UserID, "role": item.Role})
}
func (h Handler) revokeWorkflowPermission(w http.ResponseWriter, r *http.Request) {
	id, _ := strconv.ParseInt(r.URL.Query().Get("user_id"), 10, 64)
	if id < 1 {
		reply(w, reqError("缺少user_id"), "", nil)
		return
	}
	permissionStore, ok := h.store.(WorkflowPermissionStore)
	if !ok {
		reply(w, reqError("权限存储不可用"), "", nil)
		return
	}
	err := permissionStore.DeleteWorkflowPermission(r.Context(), r.PathValue("id"), id)
	h.writeWorkflowAudit(r, "revoke_permission", "workflow", r.PathValue("id"), map[string]any{"target_user": id})
	reply(w, err, "撤销权限失败", map[string]any{"status": "success", "user_id": id})
}

func (h Handler) writeWorkflowAudit(r *http.Request, operation, resourceType, resourceID string, details map[string]any) {
	store, ok := h.store.(WorkflowAuditStore)
	if !ok {
		return
	}
	_ = store.CreateWorkflowAuditLog(r.Context(), WorkflowAuditLog{UserID: h.actor(r), OperationType: operation, ResourceType: resourceType, ResourceID: resourceID, Details: details, IPAddress: r.RemoteAddr})
}

func validWorkflowRole(role string) bool {
	switch strings.ToLower(strings.TrimSpace(role)) {
	case "admin", "editor", "viewer", "operator":
		return true
	default:
		return false
	}
}
func workflowRolePermissions(role string) []string {
	switch strings.ToLower(strings.TrimSpace(role)) {
	case "admin":
		return []string{"view", "edit", "execute", "manage", "delete", "share"}
	case "editor":
		return []string{"view", "edit", "execute"}
	case "operator":
		return []string{"view", "execute"}
	case "viewer":
		return []string{"view"}
	default:
		return []string{}
	}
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
