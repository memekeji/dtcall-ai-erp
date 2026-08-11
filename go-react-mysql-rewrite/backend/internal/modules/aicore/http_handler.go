package aicore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct {
	store         Store
	currentUser   func(*http.Request) (int64, bool)
	auditLogAdmin func(*http.Request) bool
	apiKeyLimiter *apiKeyRateLimiter
}
type Option func(*Handler)

func WithCurrentUser(fn func(*http.Request) (int64, bool)) Option {
	return func(h *Handler) { h.currentUser = fn }
}
func WithAuditLogAdministrator(fn func(*http.Request) bool) Option {
	return func(h *Handler) { h.auditLogAdmin = fn }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store, apiKeyLimiter: newAPIKeyRateLimiter()}
	for _, o := range options {
		o(&h)
	}
	return h
}
func (h Handler) Register(mux *http.ServeMux) {
	h.registerEnhancedWorkflow(mux)
	h.registerWorkflowInteractions(mux)
	mux.HandleFunc("/ai/", h.legacyRouter)
	mux.HandleFunc("GET /ai", func(w http.ResponseWriter, r *http.Request) {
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
	mux.HandleFunc("POST /ai/knowledge/search/", h.searchKnowledge)
	mux.HandleFunc("GET /ai/api/chats/", h.chats)
	mux.HandleFunc("POST /ai/api/chats/", h.createChat)
	mux.HandleFunc("GET /ai/api/chats/{id}/messages/", h.messages)
	mux.HandleFunc("POST /ai/api/chats/{id}/messages/", h.createMessage)
	mux.HandleFunc("GET /ai/api/operations/", h.operationConfirmations)
	mux.HandleFunc("POST /ai/api/operations/", h.createOperationConfirmation)
	mux.HandleFunc("POST /ai/api/operations/{id}/action/", h.actionOperationConfirmation)
	mux.HandleFunc("GET /ai/api/intents/", h.intentRules)
	mux.HandleFunc("POST /ai/api/intents/", h.createIntentRule)
	mux.HandleFunc("PUT /ai/api/intents/{id}/", h.updateIntentRule)
	mux.HandleFunc("DELETE /ai/api/intents/{id}/", h.deleteIntentRule)
	mux.HandleFunc("GET /ai/api/emotions/", h.emotionRules)
	mux.HandleFunc("POST /ai/api/emotions/", h.createEmotionRule)
	mux.HandleFunc("PUT /ai/api/emotions/{id}/", h.updateEmotionRule)
	mux.HandleFunc("DELETE /ai/api/emotions/{id}/", h.deleteEmotionRule)
	mux.HandleFunc("GET /ai/api/compliance-rules/", h.complianceRules)
	mux.HandleFunc("POST /ai/api/compliance-rules/", h.createComplianceRule)
	mux.HandleFunc("PUT /ai/api/compliance-rules/{id}/", h.updateComplianceRule)
	mux.HandleFunc("DELETE /ai/api/compliance-rules/{id}/", h.deleteComplianceRule)
	mux.HandleFunc("GET /ai/api/sales-strategies/", h.salesStrategies)
	mux.HandleFunc("POST /ai/api/sales-strategies/", h.createSalesStrategy)
	mux.HandleFunc("PUT /ai/api/sales-strategies/{id}/", h.updateSalesStrategy)
	mux.HandleFunc("DELETE /ai/api/sales-strategies/{id}/", h.deleteSalesStrategy)
	mux.HandleFunc("GET /ai/api/action-triggers/", h.actionTriggers)
	mux.HandleFunc("POST /ai/api/action-triggers/", h.createActionTrigger)
	mux.HandleFunc("PUT /ai/api/action-triggers/{id}/", h.updateActionTrigger)
	mux.HandleFunc("DELETE /ai/api/action-triggers/{id}/", h.deleteActionTrigger)
	mux.HandleFunc("GET /ai/agent-center/", h.agentCenterGet)
	mux.HandleFunc("POST /ai/agent-center/execute/", h.agentCenterExecute)
	mux.HandleFunc("POST /ai/agent-center/rollback/", h.agentCenterRollback)
	mux.HandleFunc("POST /ai/intent/recognize/", h.recognizeIntent)
	mux.HandleFunc("POST /ai/chat/stream/", h.chatStream)
	mux.HandleFunc("POST /ai/voice/stt/", h.voiceSTT)
	mux.HandleFunc("POST /ai/voice/tts/", h.voiceTTS)
	mux.HandleFunc("GET /ai/api-keys/", h.apiKeys)
	mux.HandleFunc("POST /ai/api-keys/", h.createAPIKey)
	mux.HandleFunc("POST /ai/api-keys/{key_id}/revoke/", h.revokeAPIKey)
	mux.HandleFunc("POST /ai/content-security/", h.contentSecurity)
	mux.HandleFunc("GET /ai/audit-logs/", h.auditLogs)
	mux.HandleFunc("GET /ai/models/list/", h.modelList)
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
func (h Handler) searchKnowledge(w http.ResponseWriter, r *http.Request) {
	var in KnowledgeSearchInput
	if !decode(w, r, &in) || strings.TrimSpace(in.Query) == "" {
		reply(w, reqError("检索关键词不能为空"), "", nil)
		return
	}
	items, e := h.store.SearchKnowledge(r.Context(), in)
	reply(w, e, "检索知识库失败", items)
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
func (h Handler) intentRules(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListIntentRules(r.Context())
	reply(w, e, "获取意图规则失败", v)
}
func (h Handler) createIntentRule(w http.ResponseWriter, r *http.Request) {
	var in IntentRuleInput
	if !decode(w, r, &in) || ValidIntentRule(in) != nil {
		reply(w, reqError("意图规则参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateIntentRule(r.Context(), in)
	reply(w, e, "创建意图规则失败", v)
}
func (h Handler) updateIntentRule(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in IntentRuleInput
	if !ok || !decode(w, r, &in) || ValidIntentRule(in) != nil {
		reply(w, reqError("意图规则参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateIntentRule(r.Context(), id, in)
	reply(w, e, "更新意图规则失败", v)
}
func (h Handler) deleteIntentRule(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	reply(w, h.store.DeleteIntentRule(r.Context(), id), "删除意图规则失败", map[string]bool{"deleted": true})
}
func (h Handler) emotionRules(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListEmotionRules(r.Context())
	reply(w, e, "获取情绪规则失败", v)
}
func (h Handler) createEmotionRule(w http.ResponseWriter, r *http.Request) {
	var in EmotionRuleInput
	if !decode(w, r, &in) || ValidEmotionRule(in) != nil {
		reply(w, reqError("情绪规则参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateEmotionRule(r.Context(), in)
	reply(w, e, "创建情绪规则失败", v)
}
func (h Handler) updateEmotionRule(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in EmotionRuleInput
	if !ok || !decode(w, r, &in) || ValidEmotionRule(in) != nil {
		reply(w, reqError("情绪规则参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateEmotionRule(r.Context(), id, in)
	reply(w, e, "更新情绪规则失败", v)
}
func (h Handler) deleteEmotionRule(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	reply(w, h.store.DeleteEmotionRule(r.Context(), id), "删除情绪规则失败", map[string]bool{"deleted": true})
}
func (h Handler) complianceRules(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListComplianceRules(r.Context())
	reply(w, e, "获取合规规则失败", v)
}
func (h Handler) createComplianceRule(w http.ResponseWriter, r *http.Request) {
	var in ComplianceRuleInput
	if !decode(w, r, &in) || ValidComplianceRule(in) != nil {
		reply(w, reqError("合规规则参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateComplianceRule(r.Context(), in)
	reply(w, e, "创建合规规则失败", v)
}
func (h Handler) updateComplianceRule(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in ComplianceRuleInput
	if !ok || !decode(w, r, &in) || ValidComplianceRule(in) != nil {
		reply(w, reqError("合规规则参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateComplianceRule(r.Context(), id, in)
	reply(w, e, "更新合规规则失败", v)
}
func (h Handler) deleteComplianceRule(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	reply(w, h.store.DeleteComplianceRule(r.Context(), id), "删除合规规则失败", map[string]bool{"deleted": true})
}
func (h Handler) salesStrategies(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListSalesStrategies(r.Context())
	reply(w, e, "获取销售策略失败", v)
}
func (h Handler) createSalesStrategy(w http.ResponseWriter, r *http.Request) {
	var in SalesStrategyInput
	if !decode(w, r, &in) || ValidSalesStrategy(in) != nil {
		reply(w, reqError("销售策略参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateSalesStrategy(r.Context(), in)
	reply(w, e, "创建销售策略失败", v)
}
func (h Handler) updateSalesStrategy(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in SalesStrategyInput
	if !ok || !decode(w, r, &in) || ValidSalesStrategy(in) != nil {
		reply(w, reqError("销售策略参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateSalesStrategy(r.Context(), id, in)
	reply(w, e, "更新销售策略失败", v)
}
func (h Handler) deleteSalesStrategy(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	reply(w, h.store.DeleteSalesStrategy(r.Context(), id), "删除销售策略失败", map[string]bool{"deleted": true})
}
func (h Handler) actionTriggers(w http.ResponseWriter, r *http.Request) {
	v, e := h.store.ListActionTriggers(r.Context())
	reply(w, e, "获取行动触发失败", v)
}
func (h Handler) createActionTrigger(w http.ResponseWriter, r *http.Request) {
	var in ActionTriggerInput
	if !decode(w, r, &in) || ValidActionTrigger(in) != nil {
		reply(w, reqError("行动触发参数无效"), "", nil)
		return
	}
	v, e := h.store.CreateActionTrigger(r.Context(), in)
	reply(w, e, "创建行动触发失败", v)
}
func (h Handler) updateActionTrigger(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	var in ActionTriggerInput
	if !ok || !decode(w, r, &in) || ValidActionTrigger(in) != nil {
		reply(w, reqError("行动触发参数无效"), "", nil)
		return
	}
	v, e := h.store.UpdateActionTrigger(r.Context(), id, in)
	reply(w, e, "更新行动触发失败", v)
}
func (h Handler) deleteActionTrigger(w http.ResponseWriter, r *http.Request) {
	id, ok := intID(r)
	if !ok {
		reply(w, reqError("参数无效"), "", nil)
		return
	}
	reply(w, h.store.DeleteActionTrigger(r.Context(), id), "删除行动触发失败", map[string]bool{"deleted": true})
}
func (h Handler) recognizeIntent(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Text    string `json:"text"`
		Content string `json:"content"`
	}
	if !decode(w, r, &body) {
		reply(w, reqError("识别文本参数无效"), "", nil)
		return
	}
	if body.Text == "" {
		body.Text = body.Content
	}
	if strings.TrimSpace(body.Text) == "" {
		reply(w, reqError("识别文本不能为空"), "", nil)
		return
	}
	intents, e := h.store.ListIntentRules(r.Context())
	if e != nil {
		reply(w, e, "获取意图规则失败", nil)
		return
	}
	emotions, e := h.store.ListEmotionRules(r.Context())
	if e != nil {
		reply(w, e, "获取情绪规则失败", nil)
		return
	}
	rules, e := h.store.ListComplianceRules(r.Context())
	if e != nil {
		reply(w, e, "获取合规规则失败", nil)
		return
	}
	reply(w, nil, "", Recognize(body.Text, intents, emotions, rules))
}
func (h Handler) chatStream(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Message string `json:"message"`
		Content string `json:"content"`
	}
	if !decode(w, r, &body) {
		http.Error(w, "聊天参数无效", http.StatusBadRequest)
		return
	}
	if body.Message == "" {
		body.Message = body.Content
	}
	if strings.TrimSpace(body.Message) == "" {
		http.Error(w, "聊天内容不能为空", http.StatusBadRequest)
		return
	}
	intents, _ := h.store.ListIntentRules(r.Context())
	emotions, _ := h.store.ListEmotionRules(r.Context())
	rules, _ := h.store.ListComplianceRules(r.Context())
	recognized := Recognize(body.Message, intents, emotions, rules)
	text := "已收到：" + body.Message
	if blocks(recognized.Compliance) {
		text = "内容因合规规则被拦截"
	}
	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("X-Accel-Buffering", "no")
	flusher, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "不支持流式响应", http.StatusInternalServerError)
		return
	}
	chunk, _ := json.Marshal(map[string]any{"delta": text, "intent": recognized.Intent, "emotion": recognized.Emotion, "compliance": recognized.Compliance})
	_, _ = w.Write([]byte("event: message\ndata: " + string(chunk) + "\n\n"))
	flusher.Flush()
	_, _ = w.Write([]byte("event: done\ndata: [DONE]\n\n"))
	flusher.Flush()
}
func (h Handler) voiceSTT(w http.ResponseWriter, r *http.Request) {
	if err := r.ParseMultipartForm(10 << 20); err != nil {
		http.Error(w, "语音文件格式无效", http.StatusBadRequest)
		return
	}
	file, header, err := r.FormFile("audio")
	if err != nil {
		http.Error(w, "未收到语音文件", http.StatusBadRequest)
		return
	}
	defer file.Close()
	suffix := ".webm"
	if dot := strings.LastIndex(header.Filename, "."); dot >= 0 {
		suffix = header.Filename[dot:]
	}
	text, err := runLocalSTT(r.Context(), file, suffix)
	if err != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		reply(w, err, "语音识别服务不可用", nil)
		return
	}
	reply(w, nil, "", map[string]any{"status": "success", "text": text, "adapter": "local_command"})
}
func (h Handler) voiceTTS(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Text       string `json:"text"`
		VoiceName  string `json:"voice_name"`
		VoiceStyle string `json:"voice_style"`
	}
	if !decode(w, r, &body) || strings.TrimSpace(body.Text) == "" {
		http.Error(w, "播报内容不能为空", http.StatusBadRequest)
		return
	}
	audio, err := runLocalTTS(r.Context(), body.Text)
	if err != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		reply(w, err, "语音播报服务不可用", nil)
		return
	}
	w.Header().Set("Content-Type", "audio/wav")
	w.Header().Set("Cache-Control", "no-store")
	_, _ = w.Write(audio)
}
func blocks(items []ComplianceMatch) bool {
	for _, item := range items {
		if item.Action == "block" {
			return true
		}
	}
	return false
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
