package inventorytransfer

import "context"

type Line struct {
	ItemID         int64   `json:"item_id"`
	FromLocationID int64   `json:"from_location_id"`
	ToLocationID   int64   `json:"to_location_id"`
	BatchNumber    string  `json:"batch_number"`
	Quantity       float64 `json:"quantity"`
	UnitCost       float64 `json:"unit_cost"`
	Amount         float64 `json:"amount"`
}
type Order struct {
	ID                int64  `json:"id"`
	Code              string `json:"code"`
	FromWarehouseName string `json:"from_warehouse_name"`
	ToWarehouseName   string `json:"to_warehouse_name"`
	Status            int    `json:"status"`
	Items             []Line `json:"items,omitempty"`
}
type Input struct {
	Code            string `json:"code"`
	FromWarehouseID int64  `json:"from_warehouse_id"`
	ToWarehouseID   int64  `json:"to_warehouse_id"`
	Remark          string `json:"remark"`
	Items           []Line `json:"items"`
}
type ListFilter struct{ Status int }
type Store interface {
	List(context.Context, ListFilter) ([]Order, error)
	Get(context.Context, int64) (Order, error)
	Create(context.Context, Input) (int64, error)
	Check(context.Context, int64, int64) error
	Execute(context.Context, int64, int64) error
	Cancel(context.Context, int64, int64) error
}
