package messagecore

import (
	"context"
	"encoding/json"
	"net/http"
	"path/filepath"
	"time"
)

type Message struct {
	ID           int64     `json:"id"`
	Title        string    `json:"title"`
	Content      string    `json:"content"`
	Priority     int       `json:"priority"`
	CategoryID   int64     `json:"-"`
	CategoryName string    `json:"category_name"`
	CategoryCode string    `json:"category_code"`
	CategoryType string    `json:"category_type"`
	Category     *Category `json:"category"`
	SenderID     int64     `json:"-"`
	SenderName   string    `json:"sender_name"`
	Sender       *Sender   `json:"sender"`
	IsRead       bool      `json:"is_read"`
	IsStarred    bool      `json:"is_starred"`
	ReadTime     string    `json:"read_time"`
	UserRelation Relation  `json:"user_relation"`
	ActionURL    string    `json:"action_url"`
	CreatedAt    string    `json:"created_at"`
}

type Category struct {
	ID   int64  `json:"id"`
	Name string `json:"name"`
	Code string `json:"code"`
	Type string `json:"type"`
	Icon string `json:"icon"`
}

type MessageCategory struct {
	ID          int64  `json:"id"`
	Name        string `json:"name"`
	Code        string `json:"code"`
	Type        string `json:"type"`
	Icon        string `json:"icon"`
	Description string `json:"description"`
	SortOrder   int    `json:"sort_order"`
	IsActive    bool   `json:"is_active"`
	CreatedAt   string `json:"created_at"`
}

type NotificationPreference struct {
	ID                 int64  `json:"id"`
	EnableEmail        bool   `json:"enable_email"`
	EnableBrowser      bool   `json:"enable_browser"`
	QuietHoursStart    string `json:"quiet_hours_start"`
	QuietHoursEnd      string `json:"quiet_hours_end"`
	NotifyAnnouncement bool   `json:"notify_announcement"`
	NotifyApproval     bool   `json:"notify_approval"`
	NotifyTask         bool   `json:"notify_task"`
	NotifyComment      bool   `json:"notify_comment"`
	NotifySystem       bool   `json:"notify_system"`
	CreatedAt          string `json:"created_at"`
	UpdatedAt          string `json:"updated_at"`
}

type MessageStats struct {
	TotalCount    int                     `json:"total_count"`
	UnreadCount   int                     `json:"unread_count"`
	StarredCount  int                     `json:"starred_count"`
	CategoryStats map[string]CategoryStat `json:"category_stats"`
}

type CategoryStat struct {
	Name   string `json:"name"`
	Total  int    `json:"total"`
	Unread int    `json:"unread"`
}

type CollaborationItem struct {
	ID            int64    `json:"id"`
	Title         string   `json:"title"`
	Status        string   `json:"status,omitempty"`
	StatusDisplay string   `json:"status_display,omitempty"`
	URL           string   `json:"url"`
	Date          string   `json:"date,omitempty"`
	ItemType      string   `json:"item_type"`
	ItemTypeLabel string   `json:"item_type_label"`
	QuickActions  []string `json:"quick_actions"`
	Summary       string   `json:"summary,omitempty"`
}

type CollaborationModule struct {
	Module string              `json:"module"`
	Name   string              `json:"name"`
	Icon   string              `json:"icon"`
	Count  int                 `json:"count"`
	Items  []CollaborationItem `json:"items"`
}

type CollaborationTarget struct {
	ID         int64  `json:"id"`
	Name       string `json:"name"`
	Username   string `json:"username"`
	Department string `json:"department"`
}

type Collaboration struct {
	TargetUser CollaborationTarget   `json:"target_user"`
	Modules    []CollaborationModule `json:"modules"`
}

type ShareItem struct {
	ID            int64    `json:"id"`
	Title         string   `json:"title"`
	Name          string   `json:"name"`
	URL           string   `json:"url"`
	Module        string   `json:"module"`
	ItemType      string   `json:"item_type"`
	ItemTypeLabel string   `json:"item_type_label"`
	CreatedAt     string   `json:"created_at"`
	Status        string   `json:"status,omitempty"`
	StatusDisplay string   `json:"status_display,omitempty"`
	QuickActions  []string `json:"quick_actions"`
	Summary       string   `json:"summary,omitempty"`
}

type ShareTypeFilter struct {
	ID    string `json:"id"`
	Label string `json:"label"`
	Count int    `json:"count"`
}

type ShareContent struct {
	Results     []ShareItem       `json:"results"`
	Count       int               `json:"count"`
	TypeFilters []ShareTypeFilter `json:"type_filters"`
}

type CardActionInput struct {
	Action         string          `json:"action"`
	Module         string          `json:"module"`
	ItemID         int64           `json:"item_id"`
	MessageID      int64           `json:"message_id"`
	ConversationID int64           `json:"conversation_id"`
	Comment        string          `json:"comment"`
	Decision       string          `json:"decision"`
	Data           json.RawMessage `json:"-"`
}

type Sender struct {
	ID       int64  `json:"id"`
	Username string `json:"username"`
	Name     string `json:"name"`
	Avatar   string `json:"avatar"`
}

type Relation struct {
	IsRead    bool   `json:"is_read"`
	IsStarred bool   `json:"is_starred"`
	ReadTime  string `json:"read_time"`
}

type Filter struct {
	Search       string
	CategoryType string
	IsRead       *bool
	IsStarred    *bool
}

type Conversation struct {
	ID               int64                `json:"id"`
	ConversationType string               `json:"conversation_type"`
	Name             string               `json:"name"`
	DirectKey        string               `json:"direct_key,omitempty"`
	OwnerID          int64                `json:"owner_id,omitempty"`
	LastMessageID    int64                `json:"last_message_id,omitempty"`
	LastMessageAt    string               `json:"last_message_at,omitempty"`
	CreatedAt        string               `json:"created_at"`
	MemberCount      int                  `json:"member_count"`
	UnreadCount      int                  `json:"unread_count"`
	IsPinned         bool                 `json:"is_pinned"`
	Members          []ConversationMember `json:"members,omitempty"`
}

type ConversationMember struct {
	UserID   int64  `json:"user_id"`
	Role     string `json:"role"`
	IsPinned bool   `json:"is_pinned"`
	JoinedAt string `json:"joined_at,omitempty"`
}

type ConversationReceipt struct {
	UserID      int64  `json:"user_id"`
	Status      string `json:"status"`
	DeliveredAt string `json:"delivered_at,omitempty"`
	ReadAt      string `json:"read_at,omitempty"`
}

// Contact 是通讯录搜索返回的轻量员工信息。
type Contact struct {
	ID             int64  `json:"id"`
	Username       string `json:"username"`
	Name           string `json:"name"`
	Avatar         string `json:"avatar"`
	Mobile         string `json:"mobile"`
	DepartmentID   int64  `json:"department_id,omitempty"`
	DepartmentName string `json:"department_name"`
}

// ContactStore 提供通讯录搜索所需的数据访问能力，保持旧 Store 实现兼容。
type ContactStore interface {
	ListContacts(context.Context, int64, string, int) ([]Contact, error)
}

// ConversationStore contains optional collaboration operations. Keeping this
// separate preserves compatibility with existing Store implementations.
type ConversationStore interface {
	AddConversationMembers(context.Context, int64, int64, []int64) ([]ConversationMember, error)
	RemoveConversationMember(context.Context, int64, int64, int64) error
	SetConversationPinned(context.Context, int64, int64, bool) error
	ListConversationReceipts(context.Context, int64, int64, int64) ([]ConversationReceipt, error)
}

// MessageExtensionStore holds compatibility APIs that are not required for
// rendering the core inbox or conversation experience.
type MessageExtensionStore interface {
	ListCategories(context.Context, string, int, int) ([]MessageCategory, int, error)
	ListAllCategories(context.Context) ([]MessageCategory, error)
	GetNotificationPreference(context.Context, int64) (NotificationPreference, error)
	SaveNotificationPreference(context.Context, int64, map[string]any) (NotificationPreference, error)
	MessageStats(context.Context, int64) (MessageStats, error)
	RecallConversationMessage(context.Context, int64, int64, int64) (ConversationMessage, error)
	Collaboration(context.Context, int64, int64) (Collaboration, error)
	ShareContent(context.Context, int64, string, string, int) (ShareContent, error)
	CardAction(context.Context, int64, CardActionInput) (map[string]any, error)
}

type ConversationInput struct {
	ConversationType string  `json:"conversation_type"`
	Name             string  `json:"name"`
	MemberIDs        []int64 `json:"member_ids"`
}

type ConversationMessage struct {
	ID             int64           `json:"id"`
	ConversationID int64           `json:"conversation"`
	Sender         *Sender         `json:"sender"`
	MessageType    string          `json:"message_type"`
	Content        string          `json:"content"`
	Metadata       json.RawMessage `json:"metadata"`
	ReplyTo        int64           `json:"reply_to,omitempty"`
	IsDeleted      bool            `json:"is_deleted"`
	CreatedAt      string          `json:"created_at"`
	UpdatedAt      string          `json:"updated_at"`
}

type ConversationMessageInput struct {
	Content     string          `json:"content"`
	MessageType string          `json:"message_type"`
	Metadata    json.RawMessage `json:"metadata"`
	ReplyTo     int64           `json:"reply_to"`
}

type Store interface {
	List(context.Context, int64, Filter) ([]Message, int, error)
	MarkRead(context.Context, int64, int64) error
	UnreadCount(context.Context, int64) (int, error)
	ListConversations(context.Context, int64) ([]Conversation, error)
	CreateConversation(context.Context, int64, ConversationInput) (Conversation, error)
	ListConversationMessages(context.Context, int64, int64) ([]ConversationMessage, error)
	SendConversationMessage(context.Context, int64, int64, ConversationMessageInput) (ConversationMessage, error)
	MarkConversationRead(context.Context, int64, int64) (int, error)
}

type BulkReadStore interface {
	MarkMessagesRead(context.Context, int64, []int64) error
}

type MessageAIAnalysis struct {
	Summary          string   `json:"summary"`
	SuggestedReplies []string `json:"suggested_replies"`
	Cached           bool     `json:"cached"`
}

type MessageAIStore interface {
	AnalyzeMessage(context.Context, int64, int64, bool) (MessageAIAnalysis, error)
}

type Authorizer interface {
	Require(string, http.Handler) http.Handler
}

type CurrentUser func(*http.Request) (int64, bool)

type Handler struct {
	store       Store
	authorizer  Authorizer
	currentUser CurrentUser
	streamEvery time.Duration
	hub         *conversationHub
	uploadRoot  string
}

type Option func(*Handler)

func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithUploadRoot(value string) Option {
	return func(h *Handler) {
		if value != "" {
			h.uploadRoot = value
		}
	}
}
func WithConversationStreamInterval(value time.Duration) Option {
	return func(h *Handler) {
		if value > 0 {
			h.streamEvery = value
		}
	}
}

func NewHandler(store Store, options ...Option) Handler {
	handler := Handler{store: store, streamEvery: 2 * time.Second, hub: newConversationHub(), uploadRoot: filepath.Join("media", "message")}
	for _, option := range options {
		option(&handler)
	}
	return handler
}
