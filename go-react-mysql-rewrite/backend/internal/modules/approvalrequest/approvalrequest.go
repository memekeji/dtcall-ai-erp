package approvalrequest

import (
	"context"
	"net/http"
)

type Request struct {
	ID          int64  `json:"id"`
	Title       string `json:"title"`
	Content     string `json:"content"`
	FlowID      int64  `json:"flow_id"`
	FlowName    string `json:"flow_name"`
	Status      string `json:"status"`
	SubmitTime  string `json:"submit_time"`
	Attachments string `json:"attachments"`
}

type Input struct {
	Title, Content, Attachments string
	FlowID                      int64
}

type Filter struct {
	Search, Status string
	Page, Limit    int
}

type Store interface {
	List(context.Context, int64, Filter) ([]Request, int, error)
	Create(context.Context, int64, Input) (Request, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
}

type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	currentUser CurrentUser
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
