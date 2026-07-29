package approvaltype

import (
	"context"
)

type Type struct {
	ID          int64  `json:"id"`
	Name        string `json:"name"`
	Code        string `json:"code"`
	Description string `json:"description"`
	Icon        string `json:"icon"`
	SortOrder   int    `json:"sort_order"`
	Active      bool   `json:"is_active"`
	CreatedAt   string `json:"created_at"`
}
type Input struct {
	Name, Description, Icon string
	SortOrder               int
	Active                  bool
}
type Filter struct {
	Search      string
	Page, Limit int
}
type Store interface {
	List(context.Context, Filter) ([]Type, int, error)
	Create(context.Context, Input) (Type, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
