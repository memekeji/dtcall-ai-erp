package aicore

import (
	"encoding/json"
	"net/http"
	"strings"
	"time"
)

func (h Handler) registerWorkflowInteractions(mux *http.ServeMux) {
	// Routes are dispatched by the /ai/workflow/ subtree because Go ServeMux
	// cannot safely combine these fixed Python paths with dynamic workflow IDs.
}

func (h Handler) workflowInteractionRouter(w http.ResponseWriter, r *http.Request) {
	path := strings.TrimPrefix(r.URL.Path, "/ai/workflow/interaction/")
	switch {
	case path == "list/" && r.Method == http.MethodGet:
		h.workflowInteractionList(w, r)
	case path == "pending/" && r.Method == http.MethodGet:
		h.pendingWorkflowInteractions(w, r)
	case path == "template/list/" && r.Method == http.MethodGet:
		h.workflowInteractionTemplates(w, r)
	case path == "template/create/" && r.Method == http.MethodPost:
		h.createWorkflowInteractionFromTemplate(w, r)
	case path == "notifications/" && r.Method == http.MethodGet:
		h.workflowInteractionNotifications(w, r)
	default:
		parts := strings.Split(strings.TrimSuffix(path, "/"), "/")
		if len(parts) == 1 && r.Method == http.MethodGet {
			r.SetPathValue("id", parts[0])
			h.workflowInteractionDetail(w, r)
			return
		}
		if len(parts) == 2 {
			r.SetPathValue("id", parts[0])
			switch {
			case parts[1] == "complete" && r.Method == http.MethodPost:
				h.completeWorkflowInteraction(w, r)
				return
			case parts[1] == "cancel" && r.Method == http.MethodPost:
				h.cancelWorkflowInteraction(w, r)
				return
			case parts[1] == "schema" && r.Method == http.MethodGet:
				h.workflowInteractionSchema(w, r)
				return
			}
		}
		http.NotFound(w, r)
	}
}
func (h Handler) workflowExecutionRouter(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.TrimSuffix(strings.TrimPrefix(r.URL.Path, "/ai/workflow/execution/"), "/"), "/")
	if len(parts) == 2 && parts[1] == "interactions" && r.Method == http.MethodGet {
		r.SetPathValue("id", parts[0])
		h.executionWorkflowInteractions(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "checkpoint" {
		r.SetPathValue("id", parts[0])
		if r.Method == http.MethodGet {
			h.workflowCheckpoints(w, r)
		} else if r.Method == http.MethodPost {
			h.createWorkflowCheckpoint(w, r)
		}
		return
	}
	http.NotFound(w, r)
}
func (h Handler) workflowCheckpointRouter(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.TrimSuffix(strings.TrimPrefix(r.URL.Path, "/ai/workflow/checkpoint/"), "/"), "/")
	if len(parts) == 2 && parts[1] == "restore" && r.Method == http.MethodPost {
		r.SetPathValue("id", parts[0])
		h.restoreWorkflowCheckpoint(w, r)
		return
	}
	http.NotFound(w, r)
}

func (h Handler) workflowInteractionList(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListWorkflowInteractions(r.Context(), WorkflowInteractionFilter{Status: r.URL.Query().Get("status"), InteractionType: r.URL.Query().Get("type"), WorkflowExecutionID: r.URL.Query().Get("execution_id")})
	reply(w, err, "获取交互列表失败", map[string]any{"items": items, "total": len(items)})
}
func (h Handler) workflowInteractionDetail(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.GetWorkflowInteraction(r.Context(), r.PathValue("id"))
	reply(w, err, "获取交互详情失败", item)
}
func (h Handler) completeWorkflowInteraction(w http.ResponseWriter, r *http.Request) {
	var in WorkflowInteractionCompleteInput
	if r.PathValue("id") == "" || !decode(w, r, &in) {
		reply(w, reqError("交互完成参数无效"), "", nil)
		return
	}
	item, err := h.store.CompleteWorkflowInteraction(r.Context(), r.PathValue("id"), in, h.actor(r))
	reply(w, err, "完成交互失败", item)
}
func (h Handler) cancelWorkflowInteraction(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Reason string `json:"reason"`
	}
	if r.PathValue("id") == "" || !decode(w, r, &in) {
		reply(w, reqError("交互取消参数无效"), "", nil)
		return
	}
	item, err := h.store.CancelWorkflowInteraction(r.Context(), r.PathValue("id"), in.Reason, h.actor(r))
	reply(w, err, "取消交互失败", item)
}
func (h Handler) pendingWorkflowInteractions(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListPendingWorkflowInteractions(r.Context(), h.actor(r), r.URL.Query().Get("execution_id"))
	reply(w, err, "获取待处理交互失败", map[string]any{"items": items, "total": len(items)})
}
func (h Handler) workflowInteractionSchema(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.GetWorkflowInteraction(r.Context(), r.PathValue("id"))
	if err != nil {
		reply(w, err, "获取交互表单配置失败", nil)
		return
	}
	reply(w, nil, "", map[string]any{"title": item.Title, "description": item.Description, "type": item.InteractionType, "schema": item.InputSchema, "timeout": item.Timeout, "is_expired": item.IsExpired})
}
func (h Handler) workflowInteractionTemplates(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListWorkflowInteractionTemplates(r.Context())
	reply(w, err, "获取交互模板列表失败", items)
}
func (h Handler) createWorkflowInteractionFromTemplate(w http.ResponseWriter, r *http.Request) {
	var in WorkflowInteractionTemplateApplyInput
	if !decode(w, r, &in) || strings.TrimSpace(in.TemplateID) == "" || strings.TrimSpace(in.WorkflowExecutionID) == "" {
		reply(w, reqError("交互模板参数无效"), "", nil)
		return
	}
	item, err := h.store.CreateWorkflowInteractionFromTemplate(r.Context(), in, h.actor(r))
	reply(w, err, "从模板创建交互失败", map[string]any{"interaction_id": item.ID, "title": item.Title, "input_schema": item.InputSchema})
}
func (h Handler) workflowCheckpoints(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListWorkflowCheckpoints(r.Context(), r.PathValue("id"))
	reply(w, err, "获取检查点列表失败", items)
}
func (h Handler) createWorkflowCheckpoint(w http.ResponseWriter, r *http.Request) {
	var in WorkflowCheckpointInput
	if !decode(w, r, &in) {
		reply(w, reqError("检查点参数无效"), "", nil)
		return
	}
	item, err := h.store.CreateWorkflowCheckpoint(r.Context(), r.PathValue("id"), in)
	reply(w, err, "创建检查点失败", map[string]any{"checkpoint_id": item.ID})
}
func (h Handler) restoreWorkflowCheckpoint(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.RestoreWorkflowCheckpoint(r.Context(), r.PathValue("id"))
	reply(w, err, "恢复检查点失败", item)
}
func (h Handler) executionWorkflowInteractions(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListWorkflowInteractions(r.Context(), WorkflowInteractionFilter{WorkflowExecutionID: r.PathValue("id")})
	reply(w, err, "获取执行交互列表失败", map[string]any{"items": items, "total": len(items)})
}

func (h Handler) workflowInteractionNotifications(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("X-Accel-Buffering", "no")
	flusher, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "不支持流式响应", http.StatusInternalServerError)
		return
	}
	ticker := time.NewTicker(5 * time.Second)
	defer ticker.Stop()
	for {
		items, err := h.store.ListPendingWorkflowInteractions(r.Context(), h.actor(r), "")
		if err != nil {
			return
		}
		if len(items) > 0 {
			payload, _ := json.Marshal(map[string]any{"type": "new_interaction", "count": len(items)})
			_, _ = w.Write([]byte("data: " + string(payload) + "\n\n"))
			flusher.Flush()
		}
		select {
		case <-r.Context().Done():
			return
		case <-ticker.C:
		}
	}
}
