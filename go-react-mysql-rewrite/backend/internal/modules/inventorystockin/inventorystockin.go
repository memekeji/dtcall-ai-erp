package inventorystockin

import (
	"context"
	"errors"
)

var ErrInvalidStatus = errors.New("invalid stock-in status")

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
	ID                 int64   `json:"id"`
	WarehouseID        int64   `json:"warehouse_id"`
	SupplierID         int64   `json:"supplier_id"`
	PurchaseOrderID    int64   `json:"purchase_order_id"`
	ProductionPlanID   int64   `json:"production_plan_id"`
	Code               string  `json:"code"`
	StockInType        string  `json:"stock_in_type"`
	StockInTypeDisplay string  `json:"stock_in_type_display"`
	WarehouseName      string  `json:"warehouse_name"`
	SupplierName       string  `json:"supplier_name"`
	TotalAmount        float64 `json:"total_amount"`
	TotalQuantity      float64 `json:"total_quantity"`
	Status             int     `json:"status"`
	StatusDisplay      string  `json:"status_display"`
	CheckerName        string  `json:"checker_name"`
	CheckTime          string  `json:"check_time"`
	StockerName        string  `json:"stocker_name"`
	StockTime          string  `json:"stock_time"`
	CreateTime         string  `json:"create_time"`
	Remark             string  `json:"remark"`
	Items              []Line  `json:"items,omitempty"`
}

type Input struct {
	Code             string `json:"code"`
	StockInType      string `json:"stock_in_type"`
	WarehouseID      int64  `json:"warehouse_id"`
	SupplierID       int64  `json:"supplier_id"`
	PurchaseOrderID  int64  `json:"purchase_order_id"`
	ProductionPlanID int64  `json:"production_plan_id"`
	Remark           string `json:"remark"`
	Items            []Line `json:"items"`
}

type ListFilter struct {
	Status      int
	StockInType string
}
type Store interface {
	List(context.Context, ListFilter) ([]Order, error)
	Get(context.Context, int64) (Order, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Check(context.Context, int64, int64) error
	Stock(context.Context, int64, int64) error
}

func typeDisplay(value string) string {
	return map[string]string{"purchase": "采购入库", "production": "生产入库", "return": "退货入库", "transfer": "调拨入库", "other": "其他入库"}[value]
}
func statusDisplay(value int) string {
	return map[int]string{1: "待审核", 2: "已审核", 3: "已入库", 4: "已取消"}[value]
}
