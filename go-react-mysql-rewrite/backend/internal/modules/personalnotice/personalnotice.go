package personalnotice

import (
	"context"
	"net/http"
)

type Notice struct {
	ID          int64  `json:"id"`
	Title       string `json:"title"`
	Content     string `json:"content"`
	NoticeType  string `json:"notice_type"`
	Top         bool   `json:"is_top"`
	Published   bool   `json:"is_published"`
	PublishTime string `json:"publish_time"`
	ExpireTime  string `json:"expire_time"`
	AuthorName  string `json:"author_name"`
}

type Filter struct {
	Search        string
	NoticeType    string
	PublishedOnly bool
}

type Store interface {
	List(context.Context, Filter) ([]Notice, int, error)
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
