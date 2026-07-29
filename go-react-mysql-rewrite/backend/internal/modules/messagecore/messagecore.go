package messagecore

import (
	"context"
	"net/http"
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

type Store interface {
	List(context.Context, int64, Filter) ([]Message, int, error)
	MarkRead(context.Context, int64, int64) error
	UnreadCount(context.Context, int64) (int, error)
}

type Authorizer interface {
	Require(string, http.Handler) http.Handler
}

type CurrentUser func(*http.Request) (int64, bool)

type Handler struct {
	store       Store
	authorizer  Authorizer
	currentUser CurrentUser
}

type Option func(*Handler)

func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }

func NewHandler(store Store, options ...Option) Handler {
	handler := Handler{store: store}
	for _, option := range options {
		option(&handler)
	}
	return handler
}
