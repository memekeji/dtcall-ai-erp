package productioncompletion

import "context"

type Report struct {
	ID                int64   `json:"id"`
	Code              string  `json:"code"`
	ProductionTaskID  int64   `json:"production_task_id"`
	ReportDate        string  `json:"report_date"`
	ReportedQuantity  float64 `json:"reported_quantity"`
	QualifiedQuantity float64 `json:"qualified_quantity"`
	DefectiveQuantity float64 `json:"defective_quantity"`
	WorkHours         float64 `json:"work_hours"`
	Remarks           string  `json:"remarks"`
	Status            int     `json:"status"`
}
type Input = Report
type Store interface {
	List(context.Context) ([]Report, error)
	Create(context.Context, Input) (int64, error)
	Approve(context.Context, int64) error
}
