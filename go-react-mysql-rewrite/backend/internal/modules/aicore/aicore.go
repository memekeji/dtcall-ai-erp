package aicore

import (
	"context"
	stderrors "errors"
	"strings"
	"time"
)

const (
	WorkflowDraft      = "draft"
	WorkflowPublished  = "published"
	WorkflowArchived   = "archived"
	ExecutionPending   = "pending"
	ExecutionRunning   = "running"
	ExecutionCompleted = "completed"
	ExecutionFailed    = "failed"
	ExecutionCancelled = "cancelled"
)

type ModelConfig struct {
	ID             int64    `json:"id"`
	Name           string   `json:"name"`
	APIBase        string   `json:"api_base"`
	APIKey         string   `json:"api_key,omitempty"`
	ModelNames     []string `json:"model_names"`
	EmbeddingModel string   `json:"embedding_model"`
	IsDefault      bool     `json:"is_default"`
	IsActive       bool     `json:"is_active"`
	CreatedAt      string   `json:"created_at,omitempty"`
	UpdatedAt      string   `json:"updated_at,omitempty"`
}
type ModelConfigInput struct {
	Name           string   `json:"name"`
	APIBase        string   `json:"api_base"`
	APIKey         string   `json:"api_key"`
	ModelNames     []string `json:"model_names"`
	EmbeddingModel string   `json:"embedding_model"`
	IsDefault      bool     `json:"is_default"`
	IsActive       *bool    `json:"is_active"`
}
type Workflow struct {
	ID          string               `json:"id"`
	Name        string               `json:"name"`
	Description string               `json:"description"`
	Status      string               `json:"status"`
	IsPublic    bool                 `json:"is_public"`
	OwnerID     int64                `json:"owner_id,omitempty"`
	CreatedAt   string               `json:"created_at,omitempty"`
	UpdatedAt   string               `json:"updated_at,omitempty"`
	Nodes       []WorkflowNode       `json:"nodes,omitempty"`
	Connections []WorkflowConnection `json:"connections,omitempty"`
}
type WorkflowInput struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	Status      string `json:"status"`
	IsPublic    bool   `json:"is_public"`
}
type WorkflowPermission struct {
	ID         int64  `json:"id,omitempty"`
	WorkflowID string `json:"workflow_id"`
	UserID     int64  `json:"user_id"`
	UserName   string `json:"user_name,omitempty"`
	Role       string `json:"role"`
	GrantedBy  int64  `json:"granted_by,omitempty"`
	CreatedAt  string `json:"granted_at,omitempty"`
	IsActive   bool   `json:"is_active"`
}

type WorkflowPermissionStore interface {
	ListWorkflowPermissions(context.Context, string) ([]WorkflowPermission, error)
	UpsertWorkflowPermission(context.Context, string, int64, string, int64) (WorkflowPermission, error)
	DeleteWorkflowPermission(context.Context, string, int64) error
}

type WorkflowVariable struct {
	ID           int64  `json:"id"`
	WorkflowID   string `json:"workflow_id"`
	Name         string `json:"name"`
	DataType     string `json:"data_type"`
	DefaultValue any    `json:"default_value"`
	Description  string `json:"description"`
	IsRequired   bool   `json:"is_required"`
}

type WorkflowVariableStore interface {
	ListWorkflowVariables(context.Context, string) ([]WorkflowVariable, error)
}

type WorkflowAuditLog struct {
	ID            int64          `json:"id"`
	UserID        int64          `json:"user_id,omitempty"`
	OperationType string         `json:"operation_type"`
	ResourceType  string         `json:"resource_type"`
	ResourceID    string         `json:"resource_id"`
	Details       map[string]any `json:"details"`
	IPAddress     string         `json:"ip_address,omitempty"`
	CreatedAt     string         `json:"created_at"`
}

type WorkflowAuditStore interface {
	CreateWorkflowAuditLog(context.Context, WorkflowAuditLog) error
	ListWorkflowAuditLogs(context.Context, int64, string, string, int) ([]WorkflowAuditLog, error)
}

// WorkflowAuditLogQuery represents the filters accepted by the audit-log API.
// A zero UserID deliberately means an authorized administrator is reading all logs.
type WorkflowAuditLogQuery struct {
	UserID       int64
	ResourceType string
	ResourceID   string
	StartTime    *time.Time
	EndTime      *time.Time
	Limit        int
}

type WorkflowAuditQueryStore interface {
	QueryWorkflowAuditLogs(context.Context, WorkflowAuditLogQuery) ([]WorkflowAuditLog, error)
}

type APIKey struct {
	KeyID       string     `json:"key_id"`
	KeyHash     string     `json:"-"`
	UserID      int64      `json:"user_id"`
	WorkflowIDs []string   `json:"workflow_ids"`
	Permissions []string   `json:"permissions"`
	RateLimit   int        `json:"rate_limit"`
	CreatedAt   time.Time  `json:"created_at"`
	ExpiresAt   *time.Time `json:"expires_at,omitempty"`
	LastUsedAt  *time.Time `json:"last_used_at,omitempty"`
	IsActive    bool       `json:"is_active"`
}

type APIKeyStore interface {
	ListAPIKeys(context.Context, int64) ([]APIKey, error)
	CreateAPIKey(context.Context, APIKey) (APIKey, error)
	RevokeAPIKey(context.Context, string, int64) error
}

// APIKeyAuthenticator is kept separate so stores that only manage key metadata
// remain compatible while request handlers can opt into credential validation.
type APIKeyAuthenticator interface {
	FindAPIKeyByHash(context.Context, string) (APIKey, error)
	TouchAPIKey(context.Context, string, time.Time) error
}
type WorkflowNode struct {
	ID         string         `json:"id"`
	WorkflowID string         `json:"workflow_id"`
	Name       string         `json:"name"`
	NodeType   string         `json:"node_type"`
	Config     map[string]any `json:"config"`
	PositionX  int            `json:"position_x"`
	PositionY  int            `json:"position_y"`
	IsActive   bool           `json:"is_active"`
	CreatedAt  string         `json:"created_at,omitempty"`
	UpdatedAt  string         `json:"updated_at,omitempty"`
}
type NodeInput struct {
	Name      string         `json:"name"`
	NodeType  string         `json:"node_type"`
	Config    map[string]any `json:"config"`
	PositionX int            `json:"position_x"`
	PositionY int            `json:"position_y"`
	IsActive  *bool          `json:"is_active"`
}
type WorkflowConnection struct {
	ID           string         `json:"id"`
	WorkflowID   string         `json:"workflow_id"`
	SourceNodeID string         `json:"source_node_id"`
	TargetNodeID string         `json:"target_node_id"`
	SourceHandle string         `json:"source_handle"`
	TargetHandle string         `json:"target_handle"`
	Config       map[string]any `json:"config"`
}
type Execution struct {
	ID              string         `json:"id"`
	WorkflowID      string         `json:"workflow_id"`
	WorkflowName    string         `json:"workflow_name,omitempty"`
	Status          string         `json:"status"`
	InputData       map[string]any `json:"input_data"`
	OutputData      map[string]any `json:"output_data,omitempty"`
	ErrorMessage    string         `json:"error_message"`
	CreatedByID     int64          `json:"created_by_id,omitempty"`
	CreatedAt       string         `json:"created_at,omitempty"`
	StartedAt       string         `json:"started_at,omitempty"`
	CompletedAt     string         `json:"completed_at,omitempty"`
	RetryCount      int            `json:"retry_count"`
	CancelRequested bool           `json:"cancel_requested"`
}
type ExecutionInput struct {
	InputData map[string]any `json:"input_data"`
}
type KnowledgeBase struct {
	ID            int64   `json:"id"`
	Name          string  `json:"name"`
	Description   string  `json:"description"`
	Status        string  `json:"status"`
	Visibility    string  `json:"visibility"`
	DepartmentIDs []int64 `json:"department_ids"`
	CreatorID     int64   `json:"creator_id,omitempty"`
	CreatedAt     string  `json:"created_at,omitempty"`
	UpdatedAt     string  `json:"updated_at,omitempty"`
	ItemCount     int     `json:"item_count"`
}
type KnowledgeBaseInput struct {
	Name          string  `json:"name"`
	Description   string  `json:"description"`
	Status        string  `json:"status"`
	Visibility    string  `json:"visibility"`
	DepartmentIDs []int64 `json:"department_ids"`
}
type KnowledgeItem struct {
	ID              int64          `json:"id"`
	KnowledgeBaseID int64          `json:"knowledge_base_id"`
	Title           string         `json:"title"`
	Content         string         `json:"content"`
	KnowledgeType   string         `json:"knowledge_type"`
	Metadata        map[string]any `json:"metadata"`
	Status          string         `json:"status"`
	CreatedAt       string         `json:"created_at,omitempty"`
	UpdatedAt       string         `json:"updated_at,omitempty"`
}
type KnowledgeItemInput struct {
	Title         string         `json:"title"`
	Content       string         `json:"content"`
	KnowledgeType string         `json:"knowledge_type"`
	Metadata      map[string]any `json:"metadata"`
	Status        string         `json:"status"`
}
type KnowledgeSearchInput struct {
	Query           string `json:"query"`
	KnowledgeBaseID int64  `json:"knowledge_base_id,omitempty"`
	Limit           int    `json:"limit,omitempty"`
}
type KnowledgeSearchResult struct {
	Item       KnowledgeItem `json:"item"`
	Score      float64       `json:"score"`
	Highlights []string      `json:"highlights"`
}
type Chat struct {
	ID        int64         `json:"id"`
	SessionID string        `json:"session_id"`
	Title     string        `json:"title"`
	UserID    int64         `json:"user_id,omitempty"`
	CreatedAt string        `json:"created_at,omitempty"`
	UpdatedAt string        `json:"updated_at,omitempty"`
	Messages  []ChatMessage `json:"messages,omitempty"`
}
type ChatInput struct {
	SessionID string `json:"session_id"`
	Title     string `json:"title"`
}
type ChatMessage struct {
	ID             int64          `json:"id"`
	ChatID         int64          `json:"chat_id"`
	Role           string         `json:"role"`
	Content        string         `json:"content"`
	RuntimePayload map[string]any `json:"runtime_payload"`
	CreatedAt      string         `json:"created_at,omitempty"`
}
type ChatMessageInput struct {
	Role           string         `json:"role"`
	Content        string         `json:"content"`
	RuntimePayload map[string]any `json:"runtime_payload"`
}
type OperationConfirmation struct {
	ID          int64          `json:"id"`
	SessionID   string         `json:"session_id"`
	Intent      string         `json:"intent"`
	Action      string         `json:"action"`
	Payload     map[string]any `json:"payload"`
	Status      string         `json:"status"`
	UserID      int64          `json:"user_id"`
	ConfirmedBy int64          `json:"confirmed_by,omitempty"`
	CreatedAt   string         `json:"created_at,omitempty"`
	UpdatedAt   string         `json:"updated_at,omitempty"`
}
type OperationConfirmationInput struct {
	SessionID string         `json:"session_id"`
	Intent    string         `json:"intent"`
	Action    string         `json:"action"`
	Payload   map[string]any `json:"payload"`
}
type IntentRule struct {
	ID                  int64    `json:"id"`
	IntentType          string   `json:"intent_type"`
	Keywords            []string `json:"keywords"`
	Examples            []string `json:"examples"`
	Description         string   `json:"description"`
	ConfidenceThreshold float64  `json:"confidence_threshold"`
	IsActive            bool     `json:"is_active"`
	TrainingCount       int      `json:"training_count"`
	AccuracyRate        float64  `json:"accuracy_rate"`
}
type IntentRuleInput struct {
	IntentType          string   `json:"intent_type"`
	Keywords            []string `json:"keywords"`
	Examples            []string `json:"examples"`
	Description         string   `json:"description"`
	ConfidenceThreshold float64  `json:"confidence_threshold"`
	IsActive            *bool    `json:"is_active"`
}
type EmotionRule struct {
	ID          int64    `json:"id"`
	EmotionType string   `json:"emotion_type"`
	Keywords    []string `json:"keywords"`
	Description string   `json:"description"`
	IsActive    bool     `json:"is_active"`
}
type EmotionRuleInput struct {
	EmotionType string   `json:"emotion_type"`
	Keywords    []string `json:"keywords"`
	Description string   `json:"description"`
	IsActive    *bool    `json:"is_active"`
}
type ComplianceRule struct {
	ID          int64  `json:"id"`
	RuleType    string `json:"rule_type"`
	Content     string `json:"content"`
	Description string `json:"description"`
	Severity    int    `json:"severity"`
	Action      string `json:"action"`
	IsActive    bool   `json:"is_active"`
}
type ComplianceRuleInput struct {
	RuleType    string `json:"rule_type"`
	Content     string `json:"content"`
	Description string `json:"description"`
	Severity    int    `json:"severity"`
	Action      string `json:"action"`
	IsActive    *bool  `json:"is_active"`
}
type ComplianceMatch struct {
	RuleID   int64  `json:"rule_id"`
	RuleType string `json:"rule_type"`
	Action   string `json:"action"`
	Severity int    `json:"severity"`
	Content  string `json:"content"`
}
type RecognitionResult struct {
	Intent            string            `json:"intent"`
	Confidence        float64           `json:"confidence"`
	MatchedKeywords   []string          `json:"matched_keywords"`
	Emotion           string            `json:"emotion"`
	EmotionConfidence float64           `json:"emotion_confidence"`
	Compliance        []ComplianceMatch `json:"compliance"`
}
type SalesStrategy struct {
	ID           int64          `json:"id"`
	Name         string         `json:"name"`
	StrategyType string         `json:"strategy_type"`
	Description  string         `json:"description"`
	Config       map[string]any `json:"config"`
	IsActive     bool           `json:"is_active"`
	CreatedAt    string         `json:"created_at,omitempty"`
	UpdatedAt    string         `json:"updated_at,omitempty"`
}
type SalesStrategyInput struct {
	Name         string         `json:"name"`
	StrategyType string         `json:"strategy_type"`
	Description  string         `json:"description"`
	Config       map[string]any `json:"config"`
	IsActive     *bool          `json:"is_active"`
}
type ActionTrigger struct {
	ID         int64          `json:"id"`
	Name       string         `json:"name"`
	ActionType string         `json:"action_type"`
	Conditions map[string]any `json:"conditions"`
	Config     map[string]any `json:"config"`
	IsActive   bool           `json:"is_active"`
	CreatedAt  string         `json:"created_at,omitempty"`
	UpdatedAt  string         `json:"updated_at,omitempty"`
}
type ActionTriggerInput struct {
	Name       string         `json:"name"`
	ActionType string         `json:"action_type"`
	Conditions map[string]any `json:"conditions"`
	Config     map[string]any `json:"config"`
	IsActive   *bool          `json:"is_active"`
}

// WorkflowInteraction mirrors the user interaction record used by the Python workflow engine.
type WorkflowInteraction struct {
	ID                  string         `json:"id"`
	WorkflowExecutionID string         `json:"workflow_execution_id"`
	NodeExecutionID     string         `json:"node_execution_id,omitempty"`
	InteractionType     string         `json:"type"`
	Title               string         `json:"title"`
	Description         string         `json:"description,omitempty"`
	Status              string         `json:"status"`
	Priority            string         `json:"priority"`
	InputSchema         map[string]any `json:"input_schema,omitempty"`
	InputData           map[string]any `json:"input_data,omitempty"`
	Result              map[string]any `json:"result,omitempty"`
	Comment             string         `json:"comment,omitempty"`
	RequesterID         int64          `json:"requester_id,omitempty"`
	HandlerID           int64          `json:"handler_id,omitempty"`
	Timeout             int            `json:"timeout"`
	CreatedAt           string         `json:"created_at,omitempty"`
	RespondedAt         string         `json:"responded_at,omitempty"`
	IsExpired           bool           `json:"is_expired"`
}

type WorkflowInteractionFilter struct {
	Status              string
	InteractionType     string
	WorkflowExecutionID string
}
type WorkflowInteractionCompleteInput struct {
	InputData map[string]any `json:"input_data"`
	Result    map[string]any `json:"result"`
	Comment   string         `json:"comment"`
}
type WorkflowInteractionTemplate struct {
	ID                 string         `json:"id"`
	Name               string         `json:"name"`
	Description        string         `json:"description,omitempty"`
	InteractionType    string         `json:"type"`
	InputSchema        map[string]any `json:"input_schema"`
	DefaultTitle       string         `json:"default_title"`
	DefaultDescription string         `json:"default_description,omitempty"`
	DefaultTimeout     int            `json:"default_timeout"`
}
type WorkflowInteractionTemplateApplyInput struct {
	TemplateID          string `json:"template_id"`
	WorkflowExecutionID string `json:"workflow_execution_id"`
	NodeExecutionID     string `json:"node_execution_id"`
	Title               string `json:"title"`
	Description         string `json:"description"`
}
type WorkflowCheckpoint struct {
	ID                  string         `json:"id"`
	WorkflowExecutionID string         `json:"workflow_execution_id"`
	CheckpointType      string         `json:"type"`
	Name                string         `json:"name"`
	Description         string         `json:"description,omitempty"`
	ContextData         map[string]any `json:"context_data,omitempty"`
	NodeStates          map[string]any `json:"node_states,omitempty"`
	CreatedAt           string         `json:"created_at,omitempty"`
}
type WorkflowCheckpointInput struct {
	CheckpointType string         `json:"type"`
	Name           string         `json:"name"`
	Description    string         `json:"description"`
	ContextData    map[string]any `json:"context_data"`
	NodeStates     map[string]any `json:"node_states"`
}
type WorkflowCheckpointRestore struct {
	ContextData map[string]any `json:"context_data"`
	NodeStates  map[string]any `json:"node_states"`
}

type Store interface {
	ListModelConfigs(context.Context) ([]ModelConfig, error)
	CreateModelConfig(context.Context, ModelConfigInput) (ModelConfig, error)
	UpdateModelConfig(context.Context, int64, ModelConfigInput) (ModelConfig, error)
	DeleteModelConfig(context.Context, int64) error
	ListWorkflows(context.Context) ([]Workflow, error)
	GetWorkflow(context.Context, string) (Workflow, error)
	CreateWorkflow(context.Context, WorkflowInput, int64) (Workflow, error)
	UpdateWorkflow(context.Context, string, WorkflowInput) (Workflow, error)
	DeleteWorkflow(context.Context, string) error
	CreateNode(context.Context, string, NodeInput) (WorkflowNode, error)
	UpdateNode(context.Context, string, NodeInput) (WorkflowNode, error)
	DeleteNode(context.Context, string) error
	ListExecutions(context.Context, string) ([]Execution, error)
	CreateExecution(context.Context, string, ExecutionInput, int64) (Execution, error)
	ActionExecution(context.Context, string, string) (Execution, error)
	ListKnowledgeBases(context.Context) ([]KnowledgeBase, error)
	CreateKnowledgeBase(context.Context, KnowledgeBaseInput, int64) (KnowledgeBase, error)
	ListKnowledgeItems(context.Context, int64) ([]KnowledgeItem, error)
	CreateKnowledgeItem(context.Context, int64, KnowledgeItemInput) (KnowledgeItem, error)
	SearchKnowledge(context.Context, KnowledgeSearchInput) ([]KnowledgeSearchResult, error)
	ListChats(context.Context, int64) ([]Chat, error)
	CreateChat(context.Context, ChatInput, int64) (Chat, error)
	ListMessages(context.Context, int64) ([]ChatMessage, error)
	CreateMessage(context.Context, int64, ChatMessageInput) (ChatMessage, error)
	ListOperationConfirmations(context.Context, int64) ([]OperationConfirmation, error)
	CreateOperationConfirmation(context.Context, OperationConfirmationInput, int64) (OperationConfirmation, error)
	ActionOperationConfirmation(context.Context, int64, string, int64) (OperationConfirmation, error)
	ListIntentRules(context.Context) ([]IntentRule, error)
	CreateIntentRule(context.Context, IntentRuleInput) (IntentRule, error)
	UpdateIntentRule(context.Context, int64, IntentRuleInput) (IntentRule, error)
	DeleteIntentRule(context.Context, int64) error
	ListEmotionRules(context.Context) ([]EmotionRule, error)
	CreateEmotionRule(context.Context, EmotionRuleInput) (EmotionRule, error)
	UpdateEmotionRule(context.Context, int64, EmotionRuleInput) (EmotionRule, error)
	DeleteEmotionRule(context.Context, int64) error
	ListComplianceRules(context.Context) ([]ComplianceRule, error)
	CreateComplianceRule(context.Context, ComplianceRuleInput) (ComplianceRule, error)
	UpdateComplianceRule(context.Context, int64, ComplianceRuleInput) (ComplianceRule, error)
	DeleteComplianceRule(context.Context, int64) error
	ListSalesStrategies(context.Context) ([]SalesStrategy, error)
	CreateSalesStrategy(context.Context, SalesStrategyInput) (SalesStrategy, error)
	UpdateSalesStrategy(context.Context, int64, SalesStrategyInput) (SalesStrategy, error)
	DeleteSalesStrategy(context.Context, int64) error
	ListActionTriggers(context.Context) ([]ActionTrigger, error)
	CreateActionTrigger(context.Context, ActionTriggerInput) (ActionTrigger, error)
	UpdateActionTrigger(context.Context, int64, ActionTriggerInput) (ActionTrigger, error)
	DeleteActionTrigger(context.Context, int64) error
	ListAgentOperations(context.Context, int64, string) ([]AgentOperation, error)
	CreateAgentOperation(context.Context, int64, AgentOperationInput) (AgentOperation, error)
	RollbackAgentOperation(context.Context, int64, int64) (AgentOperation, error)
	ListWorkflowInteractions(context.Context, WorkflowInteractionFilter) ([]WorkflowInteraction, error)
	GetWorkflowInteraction(context.Context, string) (WorkflowInteraction, error)
	CompleteWorkflowInteraction(context.Context, string, WorkflowInteractionCompleteInput, int64) (WorkflowInteraction, error)
	CancelWorkflowInteraction(context.Context, string, string, int64) (WorkflowInteraction, error)
	ListPendingWorkflowInteractions(context.Context, int64, string) ([]WorkflowInteraction, error)
	ListWorkflowInteractionTemplates(context.Context) ([]WorkflowInteractionTemplate, error)
	CreateWorkflowInteractionFromTemplate(context.Context, WorkflowInteractionTemplateApplyInput, int64) (WorkflowInteraction, error)
	ListWorkflowCheckpoints(context.Context, string) ([]WorkflowCheckpoint, error)
	CreateWorkflowCheckpoint(context.Context, string, WorkflowCheckpointInput) (WorkflowCheckpoint, error)
	RestoreWorkflowCheckpoint(context.Context, string) (WorkflowCheckpointRestore, error)
}

var validNodeTypes = map[string]bool{"ai_model": true, "ai_generation": true, "ai_classification": true, "ai_extraction": true, "knowledge_retrieval": true, "intent_recognition": true, "sentiment_analysis": true, "data_input": true, "data_output": true, "condition": true, "switch": true, "loop": true, "parallel": true, "webhook": true, "api_call": true, "http_request": true, "code_execution": true, "tool_call": true, "database_query": true, "notification": true, "start": true, "end": true}

func ValidModelConfig(in ModelConfigInput) error {
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.APIBase) == "" {
		return stderrors.New("模型配置名称和接口地址不能为空")
	}
	return nil
}
func ValidWorkflow(in WorkflowInput) error {
	if strings.TrimSpace(in.Name) == "" {
		return stderrors.New("工作流名称不能为空")
	}
	if in.Status != "" && in.Status != WorkflowDraft && in.Status != WorkflowPublished && in.Status != WorkflowArchived {
		return stderrors.New("工作流状态无效")
	}
	return nil
}
func ValidNode(in NodeInput) error {
	if strings.TrimSpace(in.Name) == "" || !validNodeTypes[in.NodeType] {
		return stderrors.New("节点名称或类型无效")
	}
	return nil
}
func ValidKnowledgeBase(in KnowledgeBaseInput) error {
	if strings.TrimSpace(in.Name) == "" {
		return stderrors.New("知识库名称不能为空")
	}
	return nil
}
func ValidKnowledgeItem(in KnowledgeItemInput) error {
	if strings.TrimSpace(in.Title) == "" || strings.TrimSpace(in.Content) == "" {
		return stderrors.New("知识条目标题和内容不能为空")
	}
	return nil
}
func ValidMessage(in ChatMessageInput) error {
	if strings.TrimSpace(in.Content) == "" || (in.Role != "user" && in.Role != "assistant" && in.Role != "system") {
		return stderrors.New("消息角色或内容无效")
	}
	return nil
}
func ValidOperationConfirmation(in OperationConfirmationInput) error {
	if strings.TrimSpace(in.Intent) == "" || strings.TrimSpace(in.Action) == "" {
		return stderrors.New("操作意图和操作类型不能为空")
	}
	return nil
}
func ValidIntentRule(in IntentRuleInput) error {
	if strings.TrimSpace(in.IntentType) == "" {
		return stderrors.New("意图类型不能为空")
	}
	return nil
}
func ValidEmotionRule(in EmotionRuleInput) error {
	if strings.TrimSpace(in.EmotionType) == "" {
		return stderrors.New("情绪类型不能为空")
	}
	return nil
}
func ValidComplianceRule(in ComplianceRuleInput) error {
	if strings.TrimSpace(in.RuleType) == "" || strings.TrimSpace(in.Content) == "" || (in.Action != "" && in.Action != "block" && in.Action != "warn" && in.Action != "log") || in.Severity < 0 || in.Severity > 5 {
		return stderrors.New("合规规则参数无效")
	}
	return nil
}
func ValidSalesStrategy(in SalesStrategyInput) error {
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.StrategyType) == "" {
		return stderrors.New("销售策略名称和类型不能为空")
	}
	return nil
}
func ValidActionTrigger(in ActionTriggerInput) error {
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.ActionType) == "" {
		return stderrors.New("行动触发名称和类型不能为空")
	}
	return nil
}
func OperationConfirmationAction(status, action string) error {
	if status != "pending" || (action != "confirm" && action != "cancel") {
		return stderrors.New("操作确认状态无效")
	}
	return nil
}
