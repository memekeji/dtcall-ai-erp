package productionroute

import "context"

type ProcedureItem struct {
	ID                 int64   `json:"id"`
	ProcedureID        int64   `json:"procedure_id"`
	ProcedureName      string  `json:"procedure_name"`
	ProcedureCode      string  `json:"procedure_code"`
	Sequence           int     `json:"sequence"`
	EstimatedTime      float64 `json:"estimated_time"`
	Workstation        string  `json:"workstation"`
	WorkInstruction    string  `json:"work_instruction"`
	QualityCheckPoints string  `json:"quality_check_points"`
	CycleTime          float64 `json:"cycle_time"`
}

type ProcedureSet struct {
	ID          int64           `json:"id"`
	Name        string          `json:"name"`
	Code        string          `json:"code"`
	Description string          `json:"description"`
	TotalTime   float64         `json:"total_time"`
	TotalCost   float64         `json:"total_cost"`
	Status      int             `json:"status"`
	Items       []ProcedureItem `json:"items"`
}

type ProcedureSetInput struct {
	Name        string          `json:"name"`
	Code        string          `json:"code"`
	Description string          `json:"description"`
	Status      int             `json:"status"`
	Items       []ProcedureItem `json:"items"`
}

type ProcessRoute struct {
	ID            int64           `json:"id"`
	Name          string          `json:"name"`
	Code          string          `json:"code"`
	Description   string          `json:"description"`
	ProductID     int64           `json:"product_id"`
	TotalTime     float64         `json:"total_time"`
	TotalCost     float64         `json:"total_cost"`
	Status        int             `json:"status"`
	Version       string          `json:"version"`
	EffectiveDate string          `json:"effective_date"`
	ExpiryDate    string          `json:"expiry_date"`
	Items         []ProcedureItem `json:"items"`
}

type ProcessRouteInput struct {
	Name          string          `json:"name"`
	Code          string          `json:"code"`
	Description   string          `json:"description"`
	ProductID     int64           `json:"product_id"`
	Status        int             `json:"status"`
	Version       string          `json:"version"`
	EffectiveDate string          `json:"effective_date"`
	ExpiryDate    string          `json:"expiry_date"`
	Items         []ProcedureItem `json:"items"`
}

type Store interface {
	ListProcedureSets(context.Context) ([]ProcedureSet, error)
	CreateProcedureSet(context.Context, ProcedureSetInput) (int64, error)
	UpdateProcedureSet(context.Context, int64, ProcedureSetInput) error
	DeleteProcedureSet(context.Context, int64) error
	ListProcessRoutes(context.Context) ([]ProcessRoute, error)
	CreateProcessRoute(context.Context, ProcessRouteInput) (int64, error)
	UpdateProcessRoute(context.Context, int64, ProcessRouteInput) error
	DeleteProcessRoute(context.Context, int64) error
	AuditProcessRoute(context.Context, int64) error
	CopyProcessRoute(context.Context, int64) (int64, error)
}
