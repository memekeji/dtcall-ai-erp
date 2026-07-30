package inventorystockcheck

import "context"

type Line struct {
	ItemID         int64   `json:"item_id"`
	LocationID     int64   `json:"location_id"`
	BatchNumber    string  `json:"batch_number"`
	SystemQuantity float64 `json:"system_quantity"`
	ActualQuantity float64 `json:"actual_quantity"`
	Difference     float64 `json:"difference"`
	UnitCost       float64 `json:"unit_cost"`
}
type Order struct {
	ID            int64  `json:"id"`
	Code          string `json:"code"`
	WarehouseName string `json:"warehouse_name"`
	Status        int    `json:"status"`
	Items         []Line `json:"items,omitempty"`
}
type Input struct {
	WarehouseID int64  `json:"warehouse_id"`
	CheckType   string `json:"check_type"`
	Items       []Line `json:"items"`
}
type Filter struct{ Status int }
type Store interface {
	List(context.Context, Filter) ([]Order, error)
	Get(context.Context, int64) (Order, error)
	Create(context.Context, Input) (int64, error)
	Complete(context.Context, int64, int64) error
}
