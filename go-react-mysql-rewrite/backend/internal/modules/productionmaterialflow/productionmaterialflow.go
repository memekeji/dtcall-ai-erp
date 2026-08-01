package productionmaterialflow

import "context"

type DocumentType string

const (
	Issue  DocumentType = "issue"
	Return DocumentType = "return"
	Scrap  DocumentType = "scrap"
)

type Item struct {
	ID                    int64   `json:"id"`
	ItemID                int64   `json:"item_id"`
	MaterialRequestItemID int64   `json:"material_request_item_id"`
	ItemCode              string  `json:"item_code"`
	ItemName              string  `json:"item_name"`
	Specification         string  `json:"specification"`
	Unit                  string  `json:"unit"`
	Quantity              float64 `json:"quantity"`
	UnitCost              float64 `json:"unit_cost"`
	Amount                float64 `json:"amount"`
	Remark                string  `json:"remark"`
}

type Document struct {
	ID                 int64        `json:"id"`
	Code               string       `json:"code"`
	DocumentType       DocumentType `json:"document_type"`
	ProductionPlanID   int64        `json:"production_plan_id"`
	ProductionPlanName string       `json:"production_plan_name"`
	MaterialIssueID    int64        `json:"material_issue_id"`
	MaterialRequestID  int64        `json:"material_request_id"`
	WarehouseID        int64        `json:"warehouse_id"`
	WarehouseName      string       `json:"warehouse_name"`
	DocumentDate       string       `json:"document_date"`
	Status             int          `json:"status"`
	StatusDisplay      string       `json:"status_display"`
	TotalQuantity      float64      `json:"total_quantity"`
	TotalAmount        float64      `json:"total_amount"`
	Reason             string       `json:"reason"`
	Description        string       `json:"description"`
	Items              []Item       `json:"items,omitempty"`
}

type Input struct {
	Code              string `json:"code"`
	ProductionPlanID  int64  `json:"production_plan_id"`
	MaterialIssueID   int64  `json:"material_issue_id"`
	MaterialRequestID int64  `json:"material_request_id"`
	WarehouseID       int64  `json:"warehouse_id"`
	DocumentDate      string `json:"document_date"`
	Reason            string `json:"reason"`
	Description       string `json:"description"`
	Items             []Item `json:"items"`
	DocumentType      DocumentType
}

type Store interface {
	List(context.Context, DocumentType) ([]Document, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Transition(context.Context, int64, int64, DocumentType, string) error
}
