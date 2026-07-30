package inventorypurchase

import "context"

type Line struct {
	ItemID    int64   `json:"item_id"`
	Quantity  float64 `json:"quantity"`
	UnitPrice float64 `json:"unit_price"`
	Amount    float64 `json:"amount"`
}
type Order struct {
	ID           int64  `json:"id"`
	Code         string `json:"code"`
	SupplierName string `json:"supplier_name"`
	Status       int    `json:"status"`
	Items        []Line `json:"items,omitempty"`
}
type Input struct {
	SupplierID  int64  `json:"supplier_id"`
	WarehouseID int64  `json:"warehouse_id"`
	Items       []Line `json:"items"`
}
type Filter struct{ Status int }
type Store interface {
	List(context.Context, Filter) ([]Order, error)
	Get(context.Context, int64) (Order, error)
	Create(context.Context, Input) (int64, error)
	Review(context.Context, int64, int64) error
	Receive(context.Context, int64, int64) error
}
