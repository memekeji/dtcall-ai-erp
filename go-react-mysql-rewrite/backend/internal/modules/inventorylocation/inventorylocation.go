package inventorylocation

import (
	"context"
	"errors"
)

var (
	ErrNotFound     = errors.New("not found")
	ErrHasChildren  = errors.New("has children")
	ErrHasInventory = errors.New("has inventory")
)

type Location struct {
	ID, WarehouseID, ParentID int64   `json:"id"`
	WarehouseName             string  `json:"warehouse_name"`
	ParentName                string  `json:"parent_name"`
	Name                      string  `json:"name"`
	Code                      string  `json:"code"`
	LocationType              string  `json:"location_type"`
	Capacity                  float64 `json:"capacity"`
	Status                    int     `json:"status"`
	StatusDisplay             string  `json:"status_display"`
	Sort                      int     `json:"sort"`
	FullPath                  string  `json:"full_path"`
}
type Input struct {
	WarehouseID, ParentID    int64
	Name, Code, LocationType string
	Capacity                 float64
	Status, Sort             int
}
type Store interface {
	List(context.Context, int64) ([]Location, error)
	Get(context.Context, int64) (Location, error)
	Create(context.Context, Input) (Location, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
