package productionprocedure

import "context"

type Procedure struct {
	ID           int64   `json:"id"`
	Name         string  `json:"name"`
	Code         string  `json:"code"`
	Description  string  `json:"description"`
	StandardTime float64 `json:"standard_time"`
	CostPerHour  float64 `json:"cost_per_hour"`
	DepartmentID int64   `json:"department_id"`
	Sort         int     `json:"sort"`
	Status       int     `json:"status"`
}
type Input struct {
	Name         string  `json:"name"`
	Code         string  `json:"code"`
	Description  string  `json:"description"`
	StandardTime float64 `json:"standard_time"`
	CostPerHour  float64 `json:"cost_per_hour"`
	DepartmentID int64   `json:"department_id"`
	Sort         int     `json:"sort"`
	Status       int     `json:"status"`
}
type Store interface {
	List(context.Context) ([]Procedure, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
