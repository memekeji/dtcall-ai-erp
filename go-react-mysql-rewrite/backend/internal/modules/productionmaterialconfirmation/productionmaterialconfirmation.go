package productionmaterialconfirmation

import "context"

type Confirmation struct {
	ID                 int64   `json:"id"`
	ProductionPlanID   int64   `json:"production_plan_id"`
	ProductionPlanName string  `json:"production_plan_name"`
	MaterialIssueID    int64   `json:"material_issue_id"`
	MaterialIssueCode  string  `json:"material_issue_code"`
	ConfirmedQuantity  float64 `json:"confirmed_quantity"`
	ConfirmedBy        int64   `json:"confirmed_by"`
	ConfirmTime        string  `json:"confirm_time"`
	Remarks            string  `json:"remarks"`
}

type ConfirmationInput struct {
	ProductionPlanID  int64   `json:"production_plan_id"`
	MaterialIssueID   int64   `json:"material_issue_id"`
	ConfirmedQuantity float64 `json:"confirmed_quantity"`
	ConfirmedBy       int64   `json:"confirmed_by"`
	ConfirmTime       string  `json:"confirm_time"`
	Remarks           string  `json:"remarks"`
}

type Consumption struct {
	ID                 int64   `json:"id"`
	ProductionTaskID   int64   `json:"production_task_id"`
	ProductionTaskCode string  `json:"production_task_code"`
	ResourceType       string  `json:"resource_type"`
	ResourceName       string  `json:"resource_name"`
	ConsumedQuantity   float64 `json:"consumed_quantity"`
	Unit               string  `json:"unit"`
	Cost               float64 `json:"cost"`
	ConsumptionTime    string  `json:"consumption_time"`
	CreatedBy          int64   `json:"created_by"`
}

type ConsumptionInput struct {
	ProductionTaskID int64   `json:"production_task_id"`
	ResourceType     string  `json:"resource_type"`
	ResourceName     string  `json:"resource_name"`
	ConsumedQuantity float64 `json:"consumed_quantity"`
	Unit             string  `json:"unit"`
	Cost             float64 `json:"cost"`
	ConsumptionTime  string  `json:"consumption_time"`
	CreatedBy        int64   `json:"created_by"`
}

type Store interface {
	ListConfirmations(context.Context) ([]Confirmation, error)
	CreateConfirmation(context.Context, ConfirmationInput) (int64, error)
	UpdateConfirmation(context.Context, int64, ConfirmationInput) error
	DeleteConfirmation(context.Context, int64) error
	ListConsumptions(context.Context) ([]Consumption, error)
	CreateConsumption(context.Context, ConsumptionInput) (int64, error)
	UpdateConsumption(context.Context, int64, ConsumptionInput) error
	DeleteConsumption(context.Context, int64) error
}
