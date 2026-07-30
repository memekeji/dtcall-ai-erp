package inventoryalert

import "context"

type Alert struct {
	ID              int64   `json:"id"`
	ItemCode        string  `json:"item_code"`
	ItemName        string  `json:"item_name"`
	WarehouseName   string  `json:"warehouse_name"`
	AlertType       string  `json:"alert_type"`
	CurrentQuantity float64 `json:"current_quantity"`
	ThresholdValue  float64 `json:"threshold_value"`
	Message         string  `json:"message"`
	Status          int     `json:"status"`
}
type Filter struct {
	AlertType string
	Status    int
}
type Store interface {
	List(context.Context, Filter) ([]Alert, error)
	Handle(context.Context, int64, int, int64) error
	Scan(context.Context) (int, error)
}
