package aicore

import (
	"context"
	stderrors "errors"
	"strings"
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
	ListChats(context.Context, int64) ([]Chat, error)
	CreateChat(context.Context, ChatInput, int64) (Chat, error)
	ListMessages(context.Context, int64) ([]ChatMessage, error)
	CreateMessage(context.Context, int64, ChatMessageInput) (ChatMessage, error)
	ListOperationConfirmations(context.Context, int64) ([]OperationConfirmation, error)
	CreateOperationConfirmation(context.Context, OperationConfirmationInput, int64) (OperationConfirmation, error)
	ActionOperationConfirmation(context.Context, int64, string, int64) (OperationConfirmation, error)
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
func OperationConfirmationAction(status, action string) error {
	if status != "pending" || (action != "confirm" && action != "cancel") {
		return stderrors.New("操作确认状态无效")
	}
	return nil
}
