package productionplan

import "context"

type Plan struct {
	ID            int64   `json:"id"`
	Name          string  `json:"name"`
	Code          string  `json:"code"`
	Quantity      float64 `json:"quantity"`
	Unit          string  `json:"unit"`
	PlanStartDate string  `json:"plan_start_date"`
	PlanEndDate   string  `json:"plan_end_date"`
	Status        int     `json:"status"`
	Priority      int     `json:"priority"`
	Description   string  `json:"description"`
}
type Input struct {
	Name          string  `json:"name"`
	Code          string  `json:"code"`
	ProductID     int64   `json:"product_id"`
	BOMID         int64   `json:"bom_id"`
	Quantity      float64 `json:"quantity"`
	Unit          string  `json:"unit"`
	PlanStartDate string  `json:"plan_start_date"`
	PlanEndDate   string  `json:"plan_end_date"`
	Priority      int     `json:"priority"`
	ManagerID     int64   `json:"manager_id"`
	Description   string  `json:"description"`
}
type Filter struct{ Status int }
type Store interface {
	List(context.Context, Filter) ([]Plan, error)
	Create(context.Context, Input) (int64, error)
	Transition(context.Context, int64, string) error
}
