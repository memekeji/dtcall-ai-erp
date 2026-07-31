package productionreceipt

import "context"

const (
	Pending  = 1
	Reviewed = 2
	Stocked  = 3
	Canceled = 4
)

type Receipt struct {
	ID                   int64   `json:"id"`
	Code                 string  `json:"code"`
	CompletionReportID   int64   `json:"completion_report_id"`
	CompletionReportCode string  `json:"completion_report_code"`
	ProductionPlanID     int64   `json:"production_plan_id"`
	ProductionPlanName   string  `json:"production_plan_name"`
	ReceiptDate          string  `json:"receipt_date"`
	ReceiptQuantity      float64 `json:"receipt_quantity"`
	StorageLocation      string  `json:"storage_location"`
	Remarks              string  `json:"remarks"`
	Status               int     `json:"status"`
	StatusDisplay        string  `json:"status_display"`
}

type Input struct {
	Code               string  `json:"code"`
	CompletionReportID int64   `json:"completion_report_id"`
	ProductionPlanID   int64   `json:"production_plan_id"`
	ReceiptDate        string  `json:"receipt_date"`
	ReceiptQuantity    float64 `json:"receipt_quantity"`
	StorageLocation    string  `json:"storage_location"`
	Remarks            string  `json:"remarks"`
}

type Store interface {
	List(context.Context) ([]Receipt, error)
	Create(context.Context, Input) (int64, error)
	Transition(context.Context, int64, string) error
}
