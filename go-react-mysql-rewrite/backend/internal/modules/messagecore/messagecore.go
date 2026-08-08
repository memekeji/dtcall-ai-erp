package messagecore

import (
	"context"
	"encoding/json"
	"net/http"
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

// ConversationStore contains optional collaboration operations. Keeping this
// separate preserves compatibility with existing Store implementations.
type ConversationStore interface {
	AddConversationMembers(context.Context, int64, int64, []int64) ([]ConversationMember, error)
	RemoveConversationMember(context.Context, int64, int64, int64) error
	SetConversationPinned(context.Context, int64, int64, bool) error
	ListConversationReceipts(context.Context, int64, int64, int64) ([]ConversationReceipt, error)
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

type Authorizer interface {
	Require(string, http.Handler) http.Handler
}

type CurrentUser func(*http.Request) (int64, bool)

type Handler struct {
	store       Store
	authorizer  Authorizer
	currentUser CurrentUser
	streamEvery time.Duration
}

type Option func(*Handler)

func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithConversationStreamInterval(value time.Duration) Option {
	return func(h *Handler) {
		if value > 0 {
			h.streamEvery = value
		}
	}
}

func NewHandler(store Store, options ...Option) Handler {
	handler := Handler{store: store, streamEvery: 2 * time.Second}
	for _, option := range options {
		option(&handler)
	}
	return handler
}
