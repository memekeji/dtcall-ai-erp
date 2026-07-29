package inventoryitem

import (
	"context"
	"errors"
)

var ErrNotFound = errors.New("not found")

type Item struct {
	ID, CategoryID                 int64 `json:"id"`
	Name, Code, CategoryName, Unit string
	StandardCost                   float64 `json:"standard_cost"`
	Status                         int     `json:"status"`
	StatusDisplay                  string  `json:"status_display"`
}
type Input struct {
	Name         string  `json:"name"`
	Code         string  `json:"code"`
	Unit         string  `json:"unit"`
	CategoryID   int64   `json:"category_id"`
	StandardCost float64 `json:"standard_cost"`
	Status       int     `json:"status"`
}
type Store interface {
	List(context.Context) ([]Item, error)
	Get(context.Context, int64) (Item, error)
	Create(context.Context, Input) (Item, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
