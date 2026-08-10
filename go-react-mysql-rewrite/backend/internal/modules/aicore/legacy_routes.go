package aicore

import (
	"archive/zip"
	"bytes"
	"io"
	"net/http"
	"path/filepath"
	"strconv"
	"strings"
)

func (h Handler) legacyRouter(w http.ResponseWriter, r *http.Request) {
	path := strings.TrimPrefix(strings.TrimSuffix(r.URL.Path, "/"), "/ai/")
	parts := strings.Split(path, "/")
	if len(parts) == 0 || path == "" {
		h.legacyNotFound(w, r)
		return
	}
	switch parts[0] {
	case "model-config":
		h.legacyModelConfig(w, r, parts[1:])
	case "config":
		if len(parts) == 4 && parts[1] == "models" && parts[3] == "validate" {
			h.legacyModelValidation(w, r, parts[2])
			return
		}
		h.legacyNotFound(w, r)
	case "workflow":
		h.legacyWorkflowRoute(w, r, parts[1:])
	case "tasks":
		h.legacyTasks(w, r, parts[1:])
	case "operation":
		h.legacyOperation(w, r, parts[1:])
	case "parse-file-content":
		if r.Method == http.MethodPost {
			h.parseFileContent(w, r)
			return
		}
		h.legacyNotFound(w, r)
	case "knowledge-base", "knowledge-item", "chat":
		h.legacyResource(w, r, parts)
	case "intent-recognition":
		h.legacyIntentRoute(w, r, parts[1:])
	case "emotion-analysis":
		h.legacyEmotionRoute(w, r, parts[1:])
	case "compliance-rule":
		h.legacyComplianceRoute(w, r, parts[1:])
	case "sales-strategy":
		h.legacySalesRoute(w, r, parts[1:])
	case "action-trigger":
		h.legacyTriggerRoute(w, r, parts[1:])
	case "log":
		if len(parts) == 2 && parts[1] == "list" && r.Method == http.MethodGet {
			reply(w, nil, "", map[string]any{"code": 0, "count": 0, "data": []any{}})
			return
		}
		h.legacyNotFound(w, r)
	default:
		h.legacyNotFound(w, r)
	}
}

func (h Handler) legacyModelConfig(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 1 && parts[0] == "list" && r.Method == http.MethodGet {
		h.modelConfigs(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "list" && parts[1] == "api" && r.Method == http.MethodGet {
		h.legacyModelConfigOptions(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "create" && r.Method == http.MethodPost {
		h.createModelConfig(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "providers" && r.Method == http.MethodGet {
		reply(w, nil, "", map[string]any{"status": "success", "providers": []map[string]any{{"id": "openai", "name": "OpenAI"}, {"id": "azure", "name": "Azure OpenAI"}, {"id": "ollama", "name": "Ollama"}}})
		return
	}
	if len(parts) == 2 && (parts[0] == "detail" || parts[0] == "validate") {
		if parts[0] == "detail" && r.Method == http.MethodGet {
			h.legacyModelDetail(w, r, parts[1])
			return
		}
		if parts[0] == "validate" && (r.Method == http.MethodGet || r.Method == http.MethodPost) {
			h.legacyModelValidation(w, r, parts[1])
			return
		}
	}
	if len(parts) == 2 && (parts[0] == "update" || parts[0] == "delete") {
		r.SetPathValue("id", parts[1])
		if parts[0] == "update" && (r.Method == http.MethodPost || r.Method == http.MethodPut) {
			h.updateModelConfig(w, r)
			return
		}
		if parts[0] == "delete" && (r.Method == http.MethodPost || r.Method == http.MethodDelete) {
			h.deleteModelConfig(w, r)
			return
		}
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacyModelDetail(w http.ResponseWriter, r *http.Request, rawID string) {
	id, err := strconv.ParseInt(rawID, 10, 64)
	if err != nil || id < 1 {
		reply(w, reqError("模型配置不存在"), "", nil)
		return
	}
	items, err := h.store.ListModelConfigs(r.Context())
	if err != nil {
		reply(w, err, "获取模型配置失败", nil)
		return
	}
	for _, item := range items {
		if item.ID == id {
			reply(w, nil, "", item)
			return
		}
	}
	reply(w, reqError("模型配置不存在"), "", nil)
}

func (h Handler) legacyModelValidation(w http.ResponseWriter, r *http.Request, rawID string) {
	id, err := strconv.ParseInt(rawID, 10, 64)
	if err != nil || id < 1 {
		reply(w, reqError("模型配置不存在"), "", nil)
		return
	}
	items, err := h.store.ListModelConfigs(r.Context())
	if err != nil {
		reply(w, err, "模型连接校验失败", nil)
		return
	}
	for _, item := range items {
		if item.ID == id {
			model := ""
			if len(item.ModelNames) > 0 {
				model = item.ModelNames[0]
			}
			reply(w, nil, "", map[string]any{"status": "success", "message": "连接配置有效", "result": "配置已加载", "details": map[string]any{"provider": providerForBase(item.APIBase), "base_url": item.APIBase, "model_name": model, "model_names": item.ModelNames}})
			return
		}
	}
	reply(w, reqError("模型配置不存在"), "", nil)
}

func (h Handler) legacyModelConfigOptions(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListModelConfigs(r.Context())
	if err != nil {
		reply(w, err, "获取模型配置失败", nil)
		return
	}
	out := make([]ModelConfig, 0, len(items))
	for _, item := range items {
		if item.IsActive {
			out = append(out, item)
		}
	}
	reply(w, nil, "", map[string]any{"success": true, "data": out, "total": len(out)})
}

func providerForBase(base string) string {
	value := strings.ToLower(base)
	if strings.Contains(value, "azure") {
		return "azure"
	}
	if strings.Contains(value, "ollama") || strings.Contains(value, "11434") {
		return "ollama"
	}
	return "openai"
}

func (h Handler) legacyWorkflowRoute(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 0 {
		h.legacyNotFound(w, r)
		return
	}
	if parts[0] == "nodes" {
		h.legacyNodeSchema(w, r, parts[1:])
		return
	}
	if len(parts) == 1 && parts[0] == "list" && r.Method == http.MethodGet {
		h.workflows(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "create" && r.Method == http.MethodPost {
		h.createWorkflow(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "list" && parts[1] == "api" && r.Method == http.MethodGet {
		h.legacyWorkflowOptions(w, r)
		return
	}
	if len(parts) == 2 && (parts[0] == "detail" || parts[0] == "html" || parts[0] == "designer") && r.Method == http.MethodGet {
		r.SetPathValue("id", parts[1])
		h.workflow(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "delete" && (r.Method == http.MethodPost || r.Method == http.MethodDelete) {
		r.SetPathValue("id", parts[0])
		h.deleteWorkflow(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "update" && (r.Method == http.MethodPost || r.Method == http.MethodPut) {
		r.SetPathValue("id", parts[0])
		h.updateWorkflow(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "update" && (r.Method == http.MethodPost || r.Method == http.MethodPut) {
		r.SetPathValue("id", parts[1])
		h.updateWorkflow(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "delete" && (r.Method == http.MethodPost || r.Method == http.MethodDelete) {
		r.SetPathValue("id", parts[1])
		h.deleteWorkflow(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "run" && r.Method == http.MethodPost {
		r.SetPathValue("id", parts[0])
		h.legacyWorkflowRun(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "publish" && (r.Method == http.MethodPost || r.Method == http.MethodPut) {
		h.legacyPublishWorkflow(w, r, parts[0])
		return
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacyWorkflowRun(w http.ResponseWriter, r *http.Request) {
	var body struct {
		InputData map[string]any `json:"input_data"`
	}
	if !decode(w, r, &body) {
		body.InputData = map[string]any{}
	}
	execution, err := h.store.CreateExecution(r.Context(), r.PathValue("id"), ExecutionInput{InputData: body.InputData}, h.actor(r))
	reply(w, err, "工作流执行失败", map[string]any{"status": "success", "execution_id": execution.ID, "message": "工作流执行已启动"})
}

func (h Handler) legacyWorkflowOptions(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListWorkflows(r.Context())
	if err != nil {
		reply(w, err, "获取工作流失败", nil)
		return
	}
	reply(w, nil, "", map[string]any{"success": true, "data": items, "total": len(items)})
}

func (h Handler) legacyPublishWorkflow(w http.ResponseWriter, r *http.Request, id string) {
	workflow, err := h.store.GetWorkflow(r.Context(), id)
	if err != nil {
		reply(w, err, "工作流不存在", nil)
		return
	}
	workflow, err = h.store.UpdateWorkflow(r.Context(), id, WorkflowInput{Name: workflow.Name, Description: workflow.Description, Status: WorkflowPublished, IsPublic: workflow.IsPublic})
	reply(w, err, "发布工作流失败", workflow)
}

func (h Handler) legacyNodeSchema(w http.ResponseWriter, r *http.Request, parts []string) {
	if r.Method != http.MethodGet {
		h.legacyNotFound(w, r)
		return
	}
	if len(parts) == 0 || parts[0] == "" {
		nodes := []map[string]any{}
		for _, kind := range supportedNodeTypes {
			nodes = append(nodes, nodeSchema(kind))
		}
		reply(w, nil, "", map[string]any{"success": true, "data": map[string]any{"nodes": nodes, "categories": []string{"input", "ai", "logic", "output"}}})
		return
	}
	kind := parts[0]
	if !isSupportedNode(kind) {
		reply(w, reqError("未找到节点类型: "+kind), "", nil)
		return
	}
	schema := nodeSchema(kind)
	if len(parts) == 1 || parts[1] == "schema" || parts[1] == "fields" {
		reply(w, nil, "", map[string]any{"success": true, "data": schema})
		return
	}
	if parts[1] == "input-schema" {
		reply(w, nil, "", map[string]any{"success": true, "data": map[string]any{"type": "object", "properties": map[string]any{}}})
		return
	}
	if parts[1] == "output-schema" {
		reply(w, nil, "", map[string]any{"success": true, "data": map[string]any{"type": "object", "properties": map[string]any{"output": map[string]string{"type": "string"}}}})
		return
	}
	if parts[1] == "options" {
		reply(w, nil, "", map[string]any{"success": true, "node_type": kind, "options": map[string]any{}})
		return
	}
	h.legacyNotFound(w, r)
}

var supportedNodeTypes = []string{"start", "end", "data_input", "data_output", "ai_generation", "ai_model", "ai_classification", "ai_extraction", "intent_recognition", "sentiment_analysis", "condition", "http_request", "api_call", "workflow_trigger"}

func isSupportedNode(kind string) bool {
	for _, item := range supportedNodeTypes {
		if item == kind {
			return true
		}
	}
	return false
}
func nodeSchema(kind string) map[string]any {
	return map[string]any{"node_type": kind, "name": kind, "description": "工作流节点", "category": nodeCategory(kind), "fields": []any{}}
}
func nodeCategory(kind string) string {
	if strings.HasPrefix(kind, "ai_") || kind == "intent_recognition" || kind == "sentiment_analysis" {
		return "ai"
	}
	if kind == "start" || kind == "data_input" {
		return "input"
	}
	if kind == "end" || kind == "data_output" {
		return "output"
	}
	return "logic"
}

func (h Handler) legacyTasks(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 0 && r.Method == http.MethodGet {
		items, err := h.store.ListWorkflows(r.Context())
		if err != nil {
			reply(w, err, "获取任务失败", nil)
			return
		}
		rows := make([]Execution, 0)
		for _, workflow := range items {
			executions, e := h.store.ListExecutions(r.Context(), workflow.ID)
			if e != nil {
				reply(w, e, "获取任务失败", nil)
				return
			}
			rows = append(rows, executions...)
		}
		stats := map[string]int{"total": len(rows), "active": 0, "completed": 0, "failed": 0}
		for _, item := range rows {
			if item.Status == ExecutionPending || item.Status == ExecutionRunning {
				stats["active"]++
			}
			if item.Status == ExecutionCompleted {
				stats["completed"]++
			}
			if item.Status == ExecutionFailed {
				stats["failed"]++
			}
		}
		reply(w, nil, "", map[string]any{"success": true, "data": rows, "stats": stats})
		return
	}
	if (len(parts) == 1 || len(parts) == 2) && r.Method == http.MethodGet {
		h.legacyTaskDetail(w, r, parts)
		return
	}
	if len(parts) == 1 && parts[0] == "action" && r.Method == http.MethodPost {
		h.legacyTaskAction(w, r)
		return
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacyTaskAction(w http.ResponseWriter, r *http.Request) {
	var body struct {
		TaskKey string `json:"task_key"`
		Action  string `json:"action"`
	}
	if !decode(w, r, &body) || (body.Action != "cancel" && body.Action != "retry") || strings.TrimSpace(body.TaskKey) == "" {
		reply(w, nil, "", map[string]any{"success": false, "message": "不支持的任务操作"})
		return
	}
	parts := strings.Split(strings.TrimPrefix(body.TaskKey, "workflow:"), ":")
	if len(parts) != 1 {
		reply(w, nil, "", map[string]any{"success": false, "message": "任务标识无效"})
		return
	}
	if body.Action == "cancel" {
		_, err := h.store.ActionExecution(r.Context(), parts[0], "cancel")
		reply(w, err, "取消任务失败", map[string]any{"success": err == nil, "message": "取消请求已提交"})
		return
	}
	workflows, err := h.store.ListWorkflows(r.Context())
	if err != nil {
		reply(w, err, "重试任务失败", nil)
		return
	}
	for _, workflow := range workflows {
		items, e := h.store.ListExecutions(r.Context(), workflow.ID)
		if e != nil {
			continue
		}
		for _, item := range items {
			if item.ID == parts[0] {
				fresh, e := h.store.CreateExecution(r.Context(), workflow.ID, ExecutionInput{InputData: item.InputData}, h.actor(r))
				reply(w, e, "重试任务失败", map[string]any{"success": e == nil, "message": "重试任务已创建", "execution_id": fresh.ID})
				return
			}
		}
	}
	reply(w, reqError("任务不存在"), "", map[string]any{"success": false, "message": "任务不存在"})
}

func (h Handler) legacyTaskDetail(w http.ResponseWriter, r *http.Request, parts []string) {
	id := parts[len(parts)-1]
	workflows, err := h.store.ListWorkflows(r.Context())
	if err != nil {
		reply(w, err, "获取任务详情失败", nil)
		return
	}
	for _, workflow := range workflows {
		items, e := h.store.ListExecutions(r.Context(), workflow.ID)
		if e != nil {
			continue
		}
		for _, item := range items {
			if item.ID == id {
				reply(w, nil, "", map[string]any{"success": true, "task_row": item, "task_object": item})
				return
			}
		}
	}
	reply(w, reqError("任务不存在"), "", nil)
}

func (h Handler) legacyOperation(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) != 1 || (parts[0] != "confirm" && parts[0] != "cancel") || r.Method != http.MethodPost {
		h.legacyNotFound(w, r)
		return
	}
	var body struct {
		OperationID int64 `json:"operation_id"`
	}
	if !decode(w, r, &body) || body.OperationID < 1 {
		reply(w, nil, "", map[string]any{"success": false, "message": "缺少必要参数"})
		return
	}
	action := parts[0]
	item, err := h.store.ActionOperationConfirmation(r.Context(), body.OperationID, action, h.actor(r))
	reply(w, err, "操作执行失败", map[string]any{"success": err == nil, "data": item})
}

func (h Handler) legacyResource(w http.ResponseWriter, r *http.Request, parts []string) {
	if parts[0] == "knowledge-base" && len(parts) == 3 && parts[1] == "list" && parts[2] == "api" && r.Method == http.MethodGet {
		items, err := h.store.ListKnowledgeBases(r.Context())
		if err != nil {
			reply(w, err, "获取知识库列表失败", nil)
			return
		}
		data := make([]map[string]any, 0)
		for _, item := range items {
			if item.Status != "published" {
				continue
			}
			data = append(data, map[string]any{"id": strconv.FormatInt(item.ID, 10), "title": item.Name, "description": item.Description, "knowledge_type": "generic"})
		}
		reply(w, nil, "", map[string]any{"success": true, "data": data, "total": len(data)})
		return
	}
	if parts[0] == "knowledge-base" && len(parts) == 2 && parts[1] == "list" && r.Method == http.MethodGet {
		h.knowledgeBases(w, r)
		return
	}
	if parts[0] == "knowledge-base" && len(parts) == 2 && parts[1] == "create" && r.Method == http.MethodPost {
		h.createKnowledgeBase(w, r)
		return
	}
	if parts[0] == "knowledge-base" && len(parts) == 2 && (parts[1] == "detail" || parts[1] == "update" || parts[1] == "delete") {
		h.legacyNotFound(w, r)
		return
	}
	if parts[0] == "knowledge-base" && len(parts) == 3 {
		id, err := strconv.ParseInt(parts[2], 10, 64)
		if err != nil || id < 1 {
			reply(w, reqError("知识库参数无效"), "", nil)
			return
		}
		store, ok := h.store.(LegacyCRUDStore)
		if !ok {
			reply(w, reqError("知识库存储不可用"), "", nil)
			return
		}
		switch parts[1] {
		case "detail":
			if r.Method == http.MethodGet {
				item, e := store.GetKnowledgeBase(r.Context(), id)
				reply(w, e, "获取知识库详情失败", item)
				return
			}
		case "delete":
			if r.Method == http.MethodPost || r.Method == http.MethodDelete {
				e := store.DeleteKnowledgeBase(r.Context(), id)
				reply(w, e, "删除知识库失败", map[string]bool{"deleted": e == nil})
				return
			}
		case "update":
			if r.Method == http.MethodPost || r.Method == http.MethodPut {
				var in KnowledgeBaseInput
				if !decode(w, r, &in) {
					reply(w, reqError("知识库参数无效"), "", nil)
					return
				}
				item, e := store.UpdateKnowledgeBase(r.Context(), id, in)
				reply(w, e, "更新知识库失败", item)
				return
			}
		}
		h.legacyNotFound(w, r)
		return
	}
	if parts[0] == "knowledge-item" && len(parts) == 2 && parts[1] == "list" && r.Method == http.MethodGet {
		bases, err := h.store.ListKnowledgeBases(r.Context())
		if err != nil {
			reply(w, err, "获取知识条目失败", nil)
			return
		}
		items := make([]KnowledgeItem, 0)
		for _, base := range bases {
			rows, e := h.store.ListKnowledgeItems(r.Context(), base.ID)
			if e != nil {
				reply(w, e, "获取知识条目失败", nil)
				return
			}
			items = append(items, rows...)
		}
		reply(w, nil, "", items)
		return
	}
	if parts[0] == "knowledge-item" && len(parts) == 2 && parts[1] == "create" && r.Method == http.MethodPost {
		var body struct {
			KnowledgeBaseID int64 `json:"knowledge_base_id"`
			KnowledgeItemInput
		}
		if !decode(w, r, &body) || body.KnowledgeBaseID < 1 || ValidKnowledgeItem(body.KnowledgeItemInput) != nil {
			reply(w, reqError("知识条目参数无效"), "", nil)
			return
		}
		item, err := h.store.CreateKnowledgeItem(r.Context(), body.KnowledgeBaseID, body.KnowledgeItemInput)
		reply(w, err, "创建知识条目失败", item)
		return
	}
	if parts[0] == "knowledge-item" && len(parts) == 3 {
		id, err := strconv.ParseInt(parts[2], 10, 64)
		store, ok := h.store.(LegacyCRUDStore)
		if err != nil || id < 1 || !ok {
			reply(w, reqError("知识条目参数无效"), "", nil)
			return
		}
		switch parts[1] {
		case "detail":
			if r.Method == http.MethodGet {
				item, e := store.GetKnowledgeItem(r.Context(), id)
				reply(w, e, "获取知识条目详情失败", item)
				return
			}
		case "delete":
			if r.Method == http.MethodPost || r.Method == http.MethodDelete {
				e := store.DeleteKnowledgeItem(r.Context(), id)
				reply(w, e, "删除知识条目失败", map[string]bool{"deleted": e == nil})
				return
			}
		case "update":
			if r.Method == http.MethodPost || r.Method == http.MethodPut {
				var in KnowledgeItemInput
				if !decode(w, r, &in) {
					reply(w, reqError("知识条目参数无效"), "", nil)
					return
				}
				item, e := store.UpdateKnowledgeItem(r.Context(), id, in)
				reply(w, e, "更新知识条目失败", item)
				return
			}
		}
	}
	if parts[0] == "knowledge-item" && len(parts) == 2 && parts[1] == "search" && (r.Method == http.MethodGet || r.Method == http.MethodPost) {
		if r.Method == http.MethodGet {
			query := r.URL.Query().Get("q")
			results, err := h.store.SearchKnowledge(r.Context(), KnowledgeSearchInput{Query: query})
			reply(w, err, "检索知识库失败", results)
			return
		}
		h.searchKnowledge(w, r)
		return
	}
	if parts[0] == "chat" && len(parts) == 1 && r.Method == http.MethodGet {
		h.chats(w, r)
		return
	}
	if parts[0] == "chat" && len(parts) == 2 && parts[1] == "create" && r.Method == http.MethodPost {
		h.createChat(w, r)
		return
	}
	if parts[0] == "chat" && len(parts) == 3 && parts[1] == "message" && parts[2] == "create" && r.Method == http.MethodPost {
		var body struct {
			ChatID int64 `json:"chat_id"`
			ChatMessageInput
		}
		if !decode(w, r, &body) || body.ChatID < 1 {
			reply(w, reqError("消息参数无效"), "", nil)
			return
		}
		item, err := h.store.CreateMessage(r.Context(), body.ChatID, body.ChatMessageInput)
		reply(w, err, "创建消息失败", item)
		return
	}
	if parts[0] == "chat" && len(parts) == 3 && parts[2] == "delete" && (r.Method == http.MethodPost || r.Method == http.MethodDelete) {
		id, err := strconv.ParseInt(parts[1], 10, 64)
		store, ok := h.store.(LegacyCRUDStore)
		if err != nil || id < 1 || !ok {
			reply(w, reqError("会话参数无效"), "", nil)
			return
		}
		err = store.DeleteChat(r.Context(), id, h.actor(r))
		reply(w, err, "删除会话失败", map[string]bool{"deleted": err == nil})
		return
	}
	if parts[0] == "chat" && len(parts) == 2 {
		id, err := strconv.ParseInt(parts[1], 10, 64)
		if err != nil || id < 1 {
			reply(w, reqError("会话参数无效"), "", nil)
			return
		}
		store, ok := h.store.(LegacyCRUDStore)
		if !ok {
			reply(w, reqError("会话存储不可用"), "", nil)
			return
		}
		if r.Method == http.MethodGet {
			item, e := store.GetChat(r.Context(), id, h.actor(r))
			reply(w, e, "获取会话详情失败", item)
			return
		}
		if r.Method == http.MethodPost || r.Method == http.MethodDelete {
			e := store.DeleteChat(r.Context(), id, h.actor(r))
			reply(w, e, "删除会话失败", map[string]bool{"deleted": e == nil})
			return
		}
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacyIntentRoute(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 1 && parts[0] == "list" && r.Method == http.MethodGet {
		h.intentRules(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "create" && r.Method == http.MethodPost {
		h.createIntentRule(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "update" {
		r.SetPathValue("id", parts[1])
		h.updateIntentRule(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "delete" {
		r.SetPathValue("id", parts[1])
		h.deleteIntentRule(w, r)
		return
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacyEmotionRoute(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 1 && parts[0] == "list" && r.Method == http.MethodGet {
		h.emotionRules(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "create" && r.Method == http.MethodPost {
		h.createEmotionRule(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "update" {
		r.SetPathValue("id", parts[1])
		h.updateEmotionRule(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "delete" {
		r.SetPathValue("id", parts[1])
		h.deleteEmotionRule(w, r)
		return
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacyComplianceRoute(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 1 && parts[0] == "list" && r.Method == http.MethodGet {
		h.complianceRules(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "create" && r.Method == http.MethodPost {
		h.createComplianceRule(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "update" {
		r.SetPathValue("id", parts[1])
		h.updateComplianceRule(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "delete" {
		r.SetPathValue("id", parts[1])
		h.deleteComplianceRule(w, r)
		return
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacySalesRoute(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 1 && parts[0] == "list" && r.Method == http.MethodGet {
		h.salesStrategies(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "create" && r.Method == http.MethodPost {
		h.createSalesStrategy(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "update" {
		r.SetPathValue("id", parts[1])
		h.updateSalesStrategy(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "delete" {
		r.SetPathValue("id", parts[1])
		h.deleteSalesStrategy(w, r)
		return
	}
	h.legacyNotFound(w, r)
}

func (h Handler) legacyTriggerRoute(w http.ResponseWriter, r *http.Request, parts []string) {
	if len(parts) == 1 && parts[0] == "list" && r.Method == http.MethodGet {
		h.actionTriggers(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "create" && r.Method == http.MethodPost {
		h.createActionTrigger(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "update" {
		r.SetPathValue("id", parts[1])
		h.updateActionTrigger(w, r)
		return
	}
	if len(parts) == 2 && parts[0] == "delete" {
		r.SetPathValue("id", parts[1])
		h.deleteActionTrigger(w, r)
		return
	}
	h.legacyNotFound(w, r)
}

func (h Handler) parseFileContent(w http.ResponseWriter, r *http.Request) {
	if err := r.ParseMultipartForm(20 << 20); err != nil {
		reply(w, reqError("文件格式无效"), "", nil)
		return
	}
	file, header, err := r.FormFile("file")
	if err != nil {
		reply(w, nil, "", map[string]any{"status": "error", "message": "未找到上传的文件"})
		return
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, 20<<20))
	if err != nil {
		reply(w, err, "文件读取失败", nil)
		return
	}
	ext := strings.TrimPrefix(strings.ToLower(filepath.Ext(header.Filename)), ".")
	content, err := parseUploadedContent(ext, data)
	if err != nil {
		reply(w, nil, "", map[string]any{"status": "error", "message": err.Error()})
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "content": content, "file_name": header.Filename, "file_extension": ext})
}

func parseUploadedContent(ext string, data []byte) (string, error) {
	switch ext {
	case "txt", "csv", "md", "json":
		return string(data), nil
	case "docx", "xlsx", "pptx":
		return zipText(data)
	default:
		return "", reqError("不支持的文件类型: " + ext)
	}
}
func zipText(data []byte) (string, error) {
	reader, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return "", reqError("Office文件解析失败，请检查文件内容后重试")
	}
	var values []string
	for _, file := range reader.File {
		if !strings.HasSuffix(file.Name, ".xml") {
			continue
		}
		stream, e := file.Open()
		if e != nil {
			continue
		}
		raw, _ := io.ReadAll(stream)
		_ = stream.Close()
		text := strings.TrimSpace(xmlText(string(raw)))
		if text != "" {
			values = append(values, text)
		}
	}
	return strings.Join(values, "\n"), nil
}
func xmlText(raw string) string {
	var out strings.Builder
	inside := false
	for _, char := range raw {
		if char == '<' {
			inside = true
			continue
		}
		if char == '>' {
			inside = false
			continue
		}
		if !inside {
			out.WriteRune(char)
		}
	}
	return strings.Join(strings.Fields(out.String()), " ")
}
func (h Handler) legacyNotFound(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) }
