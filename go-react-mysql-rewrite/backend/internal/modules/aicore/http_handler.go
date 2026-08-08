package aicore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct {
	store       Store
	currentUser func(*http.Request) (int64, bool)
}
type Option func(*Handler)

func WithCurrentUser(fn func(*http.Request) (int64, bool)) Option {
	return func(h *Handler) { h.currentUser = fn }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, o := range options {
		o(&h)
	}
	return h
}
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /ai/", func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "/#ai", http.StatusTemporaryRedirect)
	})
	mux.HandleFunc("GET /ai/api/model-configs/", h.modelConfigs)
	mux.HandleFunc("POST /ai/api/model-configs/", h.createModelConfig)
	mux.HandleFunc("PUT /ai/api/model-configs/{id}/", h.updateModelConfig)
	mux.HandleFunc("DELETE /ai/api/model-configs/{id}/", h.deleteModelConfig)
	mux.HandleFunc("GET /ai/api/workflows/", h.workflows)
	mux.HandleFunc("POST /ai/api/workflows/", h.createWorkflow)
	mux.HandleFunc("GET /ai/api/workflows/{id}/", h.workflow)
	mux.HandleFunc("PUT /ai/api/workflows/{id}/", h.updateWorkflow)
	mux.HandleFunc("DELETE /ai/api/workflows/{id}/", h.deleteWorkflow)
	mux.HandleFunc("POST /ai/api/workflows/{id}/nodes/", h.createNode)
	mux.HandleFunc("PUT /ai/api/nodes/{id}/", h.updateNode)
	mux.HandleFunc("DELETE /ai/api/nodes/{id}/", h.deleteNode)
	mux.HandleFunc("GET /ai/api/workflows/{id}/executions/", h.executions)
	mux.HandleFunc("POST /ai/api/workflows/{id}/executions/", h.createExecution)
	mux.HandleFunc("POST /ai/api/executions/{id}/action/", h.executionAction)
	mux.HandleFunc("GET /ai/api/knowledge-bases/", h.knowledgeBases)
	mux.HandleFunc("POST /ai/api/knowledge-bases/", h.createKnowledgeBase)
	mux.HandleFunc("GET /ai/api/knowledge-bases/{id}/items/", h.knowledgeItems)
	mux.HandleFunc("POST /ai/api/knowledge-bases/{id}/items/", h.createKnowledgeItem)
	mux.HandleFunc("GET /ai/api/chats/", h.chats)
	mux.HandleFunc("POST /ai/api/chats/", h.createChat)
	mux.HandleFunc("GET /ai/api/chats/{id}/messages/", h.messages)
	mux.HandleFunc("POST /ai/api/chats/{id}/messages/", h.createMessage)
	mux.HandleFunc("GET /ai/api/operations/", h.operationConfirmations)
	mux.HandleFunc("POST /ai/api/operations/", h.createOperationConfirmation)
	mux.HandleFunc("POST /ai/api/operations/{id}/action/", h.actionOperationConfirmation)
}
func (h Handler) modelConfigs(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListModelConfigs(r.Context())
	reply(w, e, "获取模型配置失败", v)
}
func (h Handler) createModelConfig(w http.ResponseWriter, r *http.Request) {
	var in ModelConfigInput
	if !decode(w, r, &in) || ValidModelConfig(in) != nil {
		reply(w, reqError("模型配置参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateModelConfig(r.Context(), in)
	reply(w, e, "创建模型配置失败", v)
}
func (h Handler) updateModelConfig(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in ModelConfigInput
	if !ok || !decode(w, r, &in) || ValidModelConfig(in) != nil {
		reply(w, reqError("模型配置参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateModelConfig(r.Context(), id, in)
	reply(w, e, "更新模型配置失败", v)
}
func (h Handler) deleteModelConfig(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	reply(w, h.store.DeleteModelConfig(r.Context(), id), "删除模型配置失败", map[string]bool{"deleted": true})
}
func (h Handler) workflows(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListWorkflows(r.Context())
	reply(w, e, "获取工作流失败", v)
}
func (h Handler) createWorkflow(w http.ResponseWriter, r *http.Request) {
	var in WorkflowInput
	if !decode(w, r, &in) || ValidWorkflow(in) != nil {
		reply(w, reqError("工作流参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateWorkflow(r.Context(), in, h.actor(r))
	reply(w, e, "创建工作流失败", v)
}
func (h Handler) workflow(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.GetWorkflow(r.Context(), r.PathValue("id"))
	reply(w, e, "获取工作流失败", v)
}
func (h Handler) updateWorkflow(w http.ResponseWriter, r *http.Request) {
	var in WorkflowInput
	if r.PathValue("id") == "" || !decode(w, r, &in) || ValidWorkflow(in) != nil {
		reply(w, reqError("工作流参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateWorkflow(r.Context(), r.PathValue("id"), in)
	reply(w, e, "更新工作流失败", v)
}
func (h Handler) deleteWorkflow(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if id == "" {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	reply(w, h.store.DeleteWorkflow(r.Context(), id), "删除工作流失败", map[string]bool{"deleted": true})
}
func (h Handler) createNode(w http.ResponseWriter, r *http.Request) {
	var in NodeInput
	if !decode(w, r, &in) || ValidNode(in) != nil {
		reply(w, reqError("节点参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateNode(r.Context(), r.PathValue("id"), in)
	reply(w, e, "创建节点失败", v)
}
func (h Handler) updateNode(w http.ResponseWriter, r *http.Request) {
	var in NodeInput
	if !decode(w, r, &in) || ValidNode(in) != nil {
		reply(w, reqError("节点参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateNode(r.Context(), r.PathValue("id"), in)
	reply(w, e, "更新节点失败", v)
}
func (h Handler) deleteNode(w http.ResponseWriter, r *http.Request) {
	reply(w, h.store.DeleteNode(r.Context(), r.PathValue("id")), "删除节点失败", map[string]bool{"deleted": true})
}
func (h Handler) executions(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListExecutions(r.Context(), r.PathValue("id"))
	reply(w, e, "获取执行记录失败", v)
}
func (h Handler) createExecution(w http.ResponseWriter, r *http.Request) {
	var in ExecutionInput
	if !decode(w, r, &in) {
		reply(w, reqError("执行参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateExecution(r.Context(), r.PathValue("id"), in, h.actor(r))
	reply(w, e, "创建执行记录失败", v)
}
func (h Handler) executionAction(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Action string `json:"action"`
	}
	if !decode(w, r, &body) || body.Action == "" {
		reply(w, reqError("执行操作参数无效"), "", nil)
		return
	}
	v, e := h.store.ActionExecution(r.Context(), r.PathValue("id"), body.Action)
	reply(w, e, "更新执行记录失败", v)
}
func (h Handler) knowledgeBases(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListKnowledgeBases(r.Context())
	reply(w, e, "获取知识库失败", v)
}
func (h Handler) createKnowledgeBase(w http.ResponseWriter, r *http.Request) {
	var in KnowledgeBaseInput
	if !decode(w, r, &in) || ValidKnowledgeBase(in) != nil {
		reply(w, reqError("知识库参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateKnowledgeBase(r.Context(), in, h.actor(r))
	reply(w, e, "创建知识库失败", v)
}
func (h Handler) knowledgeItems(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	v, e := h.store.ListKnowledgeItems(r.Context(), id)
	reply(w, e, "获取知识条目失败", v)
}
func (h Handler) createKnowledgeItem(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in KnowledgeItemInput
	if !ok || !decode(w, r, &in) || ValidKnowledgeItem(in) != nil {
		reply(w, reqError("知识条目参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateKnowledgeItem(r.Context(), id, in)
	reply(w, e, "创建知识条目失败", v)
}
func (h Handler) chats(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListChats(r.Context(), h.actor(r))
	reply(w, e, "获取会话失败", v)
}
func (h Handler) createChat(w http.ResponseWriter, r *http.Request) {
	var in ChatInput
	if !decode(w, r, &in) {
		reply(w, reqError("会话参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateChat(r.Context(), in, h.actor(r))
	reply(w, e, "创建会话失败", v)
}
func (h Handler) messages(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	v, e := h.store.ListMessages(r.Context(), id)
	reply(w, e, "获取消息失败", v)
}
func (h Handler) createMessage(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in ChatMessageInput
	if !ok || !decode(w, r, &in) || ValidMessage(in) != nil {
		reply(w, reqError("消息参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateMessage(r.Context(), id, in)
	reply(w, e, "创建消息失败", v)
}
func (h Handler) operationConfirmations(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListOperationConfirmations(r.Context(), h.actor(r))
	reply(w, e, "获取待确认操作失败", v)
}
func (h Handler) createOperationConfirmation(w http.ResponseWriter, r *http.Request) {
	var in OperationConfirmationInput
	if !decode(w, r, &in) || ValidOperationConfirmation(in) != nil {
		reply(w, reqError("操作确认参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateOperationConfirmation(r.Context(), in, h.actor(r))
	reply(w, e, "创建待确认操作失败", v)
}
func (h Handler) actionOperationConfirmation(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var body struct {
		Action string `json:"action"`
	}
	if !ok || !decode(w, r, &body) || (body.Action != "confirm" && body.Action != "cancel") {
		reply(w, reqError("操作确认参数无效"), "", nil)
		return
	}
	v, e := h.store.ActionOperationConfirmation(r.Context(), id, body.Action, h.actor(r))
	reply(w, e, "更新操作确认失败", v)
}
func (h Handler) actor(r *http.Request) int64 {
	if h.currentUser != nil {
		if id, ok := h.currentUser(r); ok {
			return id
		}
	}
	return 0
}
func decode(_ http.ResponseWriter, r *http.Request, v any) bool {
	return json.NewDecoder(r.Body).Decode(v) == nil
}
func intID(r *http.Request) (int64, bool) {
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, e == nil && id > 0
}
func reqError(v string) error { return &requestError{v} }

type requestError struct{ value string }

func (e *requestError) Error() string { return e.value }
func reply(w http.ResponseWriter, err error, fallback string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	if err != nil {
		if fallback != "" {
			err = reqError(fallback + ": " + err.Error())
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"code": 1, "msg": err.Error(), "data": data})
		return
	}
	_ = json.NewEncoder(w).Encode(map[string]any{"code": 0, "msg": "", "data": data})
}

var _ = strings.TrimSpace
