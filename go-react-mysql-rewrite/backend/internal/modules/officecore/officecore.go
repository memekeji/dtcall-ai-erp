package officecore

import (
	"context"
	"net/http"
)

// Notice is the administrative announcement model from system_notice.
type Notice struct {
	ID            int64   `json:"id"`
	Title         string  `json:"title"`
	Content       string  `json:"content"`
	NoticeType    string  `json:"notice_type"`
	Top           bool    `json:"is_top"`
	Published     bool    `json:"is_published"`
	PublishTime   string  `json:"publish_time"`
	ExpireTime    string  `json:"expire_time"`
	AuthorID      int64   `json:"author_id"`
	AuthorName    string  `json:"author_name"`
	DepartmentIDs []int64 `json:"target_department_ids"`
	UserIDs       []int64 `json:"target_user_ids"`
}

type NoticeFilter struct {
	Search     string
	NoticeType string
	Published  string
	Page       int
	Limit      int
}

type NoticeInput struct {
	ID            int64
	Title         string
	Content       string
	NoticeType    string
	Top           bool
	Published     bool
	ExpireTime    string
	DepartmentIDs []int64
	UserIDs       []int64
}

type Store interface {
	List(context.Context, NoticeFilter) ([]Notice, int, error)
	Get(context.Context, int64) (Notice, error)
	Save(context.Context, int64, NoticeInput) (Notice, error)
	Delete(context.Context, int64) error
	Publish(context.Context, int64) (Notice, error)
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
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
