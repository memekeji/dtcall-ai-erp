package productionorderchange

import "context"

const (
	Pending  = 1
	Reviewed = 2
	Executed = 3
	Rejected = 4
)

type Change struct {
	ID                 int64          `json:"id"`
	Code               string         `json:"code"`
	ProductionPlanID   int64          `json:"production_plan_id"`
	ProductionPlanName string         `json:"production_plan_name"`
	ChangeType         string         `json:"change_type"`
	ChangeReason       string         `json:"change_reason"`
	OldValue           map[string]any `json:"old_value"`
	NewValue           map[string]any `json:"new_value"`
	Status             int            `json:"status"`
	StatusDisplay      string         `json:"status_display"`
	CreateTime         string         `json:"create_time"`
	ApprovedTime       string         `json:"approved_time"`
	ExecutedTime       string         `json:"executed_time"`
}

type Input struct {
	ProductionPlanID int64          `json:"production_plan_id"`
	ChangeType       string         `json:"change_type"`
	ChangeReason     string         `json:"change_reason"`
	OldValue         map[string]any `json:"old_value"`
	NewValue         map[string]any `json:"new_value"`
}

type Store interface {
	List(context.Context) ([]Change, error)
	Create(context.Context, Input) (int64, error)
	Transition(context.Context, int64, string) error
}
