package inventorystockout

import (
	"context"
	"errors"
)

var ErrInvalidStatus = errors.New("invalid stock-out status")
var ErrInsufficientStock = errors.New("insufficient available stock")

type Line struct {
	ID           int64   `json:"id"`
	ItemID       int64   `json:"item_id"`
	LocationID   int64   `json:"location_id"`
	ItemCode     string  `json:"item_code"`
	ItemName     string  `json:"item_name"`
	LocationName string  `json:"location_name"`
	BatchNumber  string  `json:"batch_number"`
	Quantity     float64 `json:"quantity"`
	UnitCost     float64 `json:"unit_cost"`
	Amount       float64 `json:"amount"`
}

type Order struct {
	ID                  int64   `json:"id"`
	WarehouseID         int64   `json:"warehouse_id"`
	CustomerID          int64   `json:"customer_id"`
	SalesOrderID        int64   `json:"sales_order_id"`
	ProductionTaskID    int64   `json:"production_task_id"`
	Code                string  `json:"code"`
	StockOutType        string  `json:"stock_out_type"`
	StockOutTypeDisplay string  `json:"stock_out_type_display"`
	WarehouseName       string  `json:"warehouse_name"`
	CustomerName        string  `json:"customer_name"`
	TotalAmount         float64 `json:"total_amount"`
	TotalQuantity       float64 `json:"total_quantity"`
	Status              int     `json:"status"`
	StatusDisplay       string  `json:"status_display"`
	CheckerName         string  `json:"checker_name"`
	CheckTime           string  `json:"check_time"`
	StockerName         string  `json:"stocker_name"`
	StockTime           string  `json:"stock_time"`
	CreateTime          string  `json:"create_time"`
	Remark              string  `json:"remark"`
	Items               []Line  `json:"items,omitempty"`
}

type Input struct {
	Code             string `json:"code"`
	StockOutType     string `json:"stock_out_type"`
	WarehouseID      int64  `json:"warehouse_id"`
	CustomerID       int64  `json:"customer_id"`
	SalesOrderID     int64  `json:"sales_order_id"`
	ProductionTaskID int64  `json:"production_task_id"`
	Remark           string `json:"remark"`
	Items            []Line `json:"items"`
}

type ListFilter struct {
	Status       int
	StockOutType string
}

type Store interface {
	List(context.Context, ListFilter) ([]Order, error)
	Get(context.Context, int64) (Order, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Check(context.Context, int64, int64) error
	Stock(context.Context, int64, int64) error
	Cancel(context.Context, int64, int64) error
}

func typeDisplay(value string) string {
	return map[string]string{"sale": "销售出库", "production": "生产领料", "transfer": "调拨出库", "scrap": "报废出库", "other": "其他出库"}[value]
}
func statusDisplay(value int) string {
	return map[int]string{1: "待审核", 2: "已审核", 3: "已出库", 4: "已取消"}[value]
}
