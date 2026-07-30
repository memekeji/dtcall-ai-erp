package productionmaterialrequest

import "context"

const (
	Pending   = 1
	Reviewed  = 2
	Issued    = 3
	Rejected  = 4
	Cancelled = 5
)

type Item struct {
	ID              int64   `json:"id"`
	ItemID          int64   `json:"item_id"`
	BOMItemID       int64   `json:"bom_item_id"`
	MaterialName    string  `json:"material_name"`
	MaterialCode    string  `json:"material_code"`
	Specification   string  `json:"specification"`
	Unit            string  `json:"unit"`
	RequestQuantity float64 `json:"request_quantity"`
	IssuedQuantity  float64 `json:"issued_quantity"`
	UnitCost        float64 `json:"unit_cost"`
	Amount          float64 `json:"amount"`
	Remark          string  `json:"remark"`
}

type Request struct {
	ID                 int64   `json:"id"`
	Code               string  `json:"code"`
	ProductionPlanID   int64   `json:"production_plan_id"`
	ProductionPlanName string  `json:"production_plan_name"`
	ProductionTaskID   int64   `json:"production_task_id"`
	ProductionTaskCode string  `json:"production_task_code"`
	RequestDate        string  `json:"request_date"`
	Status             int     `json:"status"`
	StatusDisplay      string  `json:"status_display"`
	TotalAmount        float64 `json:"total_amount"`
	Description        string  `json:"description"`
	Items              []Item  `json:"items,omitempty"`
}

type Input struct {
	Code             string `json:"code"`
	ProductionPlanID int64  `json:"production_plan_id"`
	ProductionTaskID int64  `json:"production_task_id"`
	RequestDate      string `json:"request_date"`
	Description      string `json:"description"`
	Items            []Item `json:"items"`
}

type Store interface {
	List(context.Context) ([]Request, error)
	Create(context.Context, Input) (int64, error)
	Transition(context.Context, int64, string) error
}
