package personaltask

import (
	"context"
	"net/http"
)

type Task struct {
	ID          int64  `json:"id"`
	Title       string `json:"title"`
	Description string `json:"description"`
	Priority    int    `json:"priority"`
	Status      string `json:"status"`
	Progress    int    `json:"progress"`
}
type Input struct {
	Title, Description, Status string
	Priority, Progress         int
}
type Filter struct {
	Status   string
	Priority int
}
type Store interface {
	List(context.Context, int64, Filter) ([]Task, int, error)
	Create(context.Context, int64, Input) (Task, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
	Toggle(context.Context, int64, int64) (Task, error)
}
type CurrentUser func(*http.Request) (int64, bool)
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
type Handler struct {
	store       Store
	currentUser CurrentUser
	authorizer  Authorizer
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func NewHandler(store Store, opts ...Option) Handler {
	h := Handler{store: store}
	for _, opt := range opts {
		opt(&h)
	}
	return h
}
