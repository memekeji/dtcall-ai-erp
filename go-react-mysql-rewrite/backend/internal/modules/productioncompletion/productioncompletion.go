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
type RedFlush struct {
	ID                 int64   `json:"id"`
	Code               string  `json:"code"`
	CompletionReportID int64   `json:"completion_report_id"`
	RedFlushDate       string  `json:"red_flush_date"`
	RedFlushReason     string  `json:"red_flush_reason"`
	RedFlushQuantity   float64 `json:"red_flush_quantity"`
	Status             int     `json:"status"`
}
type RedFlushInput = RedFlush
type Store interface {
	List(context.Context) ([]Report, error)
	Create(context.Context, Input) (int64, error)
	Approve(context.Context, int64) error
	ListRedFlush(context.Context) ([]RedFlush, error)
	CreateRedFlush(context.Context, RedFlushInput) (int64, error)
	ApproveRedFlush(context.Context, int64) error
	ExecuteRedFlush(context.Context, int64) error
}
