package inventorycost

import "context"

type Adjustment struct {
	ID               int64   `json:"id"`
	Code             string  `json:"code"`
	InventoryID      int64   `json:"inventory_id"`
	ItemName         string  `json:"item_name"`
	WarehouseName    string  `json:"warehouse_name"`
	BatchNumber      string  `json:"batch_number"`
	BeforeUnitCost   float64 `json:"before_unit_cost"`
	NewUnitCost      float64 `json:"new_unit_cost"`
	Quantity         float64 `json:"quantity"`
	AdjustmentAmount float64 `json:"adjustment_amount"`
	Status           string  `json:"status"`
	StatusDisplay    string  `json:"status_display"`
	Remark           string  `json:"remark"`
	CreateTime       string  `json:"create_time"`
}

type Input struct {
	InventoryID int64   `json:"inventory_id"`
	NewUnitCost float64 `json:"new_unit_cost"`
	Remark      string  `json:"remark"`
}

type Store interface {
	List(context.Context) ([]Adjustment, error)
	Create(context.Context, Input, int64) (int64, error)
	Approve(context.Context, int64, int64) error
}

func statusDisplay(status string) string {
	return map[string]string{"pending": "待审批", "approved": "已审批", "cancelled": "已取消"}[status]
}
