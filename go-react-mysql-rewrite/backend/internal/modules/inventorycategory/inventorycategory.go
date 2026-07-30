package inventorycategory

import (
	"context"
	"errors"
)

var (
	ErrNotFound    = errors.New("inventory category not found")
	ErrHasChildren = errors.New("inventory category has children")
	ErrHasItems    = errors.New("inventory category has items")
)

type Category struct {
	ID            int64  `json:"id"`
	Name          string `json:"name"`
	Code          string `json:"code"`
	CategoryType  string `json:"category_type"`
	ParentID      int64  `json:"parent_id"`
	ParentName    string `json:"parent_name"`
	Description   string `json:"description"`
	Status        int    `json:"status"`
	StatusDisplay string `json:"status_display"`
	Sort          int    `json:"sort"`
	CreateTime    string `json:"create_time,omitempty"`
	UpdateTime    string `json:"update_time,omitempty"`
}

type Input struct {
	Name, Code, CategoryType, Description string
	ParentID                              int64
	Status, Sort                          int
}

type Store interface {
	List(context.Context) ([]Category, error)
	Get(context.Context, int64) (Category, error)
	Create(context.Context, Input) (Category, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
