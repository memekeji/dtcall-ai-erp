package approvalflow

import "context"

type Flow struct {
	ID               int64  `json:"id"`
	Name             string `json:"name"`
	Code             string `json:"code"`
	Description      string `json:"description"`
	ApprovalTypeID   *int64 `json:"approval_type_id"`
	ApprovalTypeName string `json:"approval_type_name"`
	Active           bool   `json:"is_active"`
	CreatedAt        string `json:"created_at"`
}

type Input struct {
	Name           string
	Code           string
	Description    string
	ApprovalTypeID *int64
	Active         bool
}

type Filter struct {
	Search      string
	Page, Limit int
}

type Store interface {
	List(context.Context, Filter) ([]Flow, int, error)
	Create(context.Context, Input) (Flow, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
