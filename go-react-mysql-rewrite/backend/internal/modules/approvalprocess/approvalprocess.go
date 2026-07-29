package approvalprocess

import (
	"context"
	"errors"
	"net/http"
)

var ErrNotFound = errors.New("approval task not found")

type Pending struct {
	TaskID        int64  `json:"task_id"`
	ApprovalID    int64  `json:"approval_id"`
	Title         string `json:"title"`
	FlowName      string `json:"flow_name"`
	TypeName      string `json:"type_name"`
	StepName      string `json:"step_name"`
	Content       string `json:"content"`
	Status        string `json:"status"`
	SubmitTime    string `json:"submit_time"`
	TaskCreatedAt string `json:"task_created_at"`
}

type Record struct {
	ID         int64  `json:"id"`
	ApprovalID int64  `json:"approval_id"`
	StepName   string `json:"step_name"`
	Action     string `json:"action"`
	Comment    string `json:"comment"`
	HandlerID  int64  `json:"handler_id"`
	CreatedAt  string `json:"created_at"`
}

type Filter struct {
	Search      string
	Page, Limit int
}

type ActionInput struct {
	Action  string `json:"action"`
	Comment string `json:"comment"`
}

type ActionResult struct {
	Status  string
	Message string
}

type Store interface {
	ListPending(context.Context, int64, Filter) ([]Pending, int, error)
	Action(context.Context, int64, int64, ActionInput) (ActionResult, error)
	Records(context.Context, int64, int64) ([]Record, error)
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
