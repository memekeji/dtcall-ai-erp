package productiondayplan

import (
	"context"
	"net/http"
)

type DayPlan struct {
	ID                 int64   `json:"id"`
	Name               string  `json:"name"`
	Code               string  `json:"code"`
	ProductionLine     string  `json:"production_line"`
	PlanDate           string  `json:"plan_date"`
	ProductionPlanID   int64   `json:"production_plan_id"`
	ProductionPlanName string  `json:"production_plan_name"`
	Quantity           string  `json:"quantity"`
	CompletedQuantity  string  `json:"completed_quantity"`
	CompletionRate     float64 `json:"completion_rate"`
	Status             int     `json:"status"`
	StatusDisplay      string  `json:"status_display"`
	ManagerID          int64   `json:"manager_id"`
	ManagerName        string  `json:"manager_name"`
	Description        string  `json:"description"`
	CreateTime         string  `json:"create_time"`
}

type Input struct {
	Name, Code, ProductionLine, PlanDate, Quantity, CompletedQuantity, Description string
	ProductionPlanID, ManagerID                                                    int64
	Status                                                                         int
}
type Filter struct {
	Search              string
	Status, Page, Limit int
	ProductionPlanID    int64
}
type Store interface {
	List(context.Context, Filter) ([]DayPlan, int, error)
	Create(context.Context, int64, Input) (DayPlan, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
	Transition(context.Context, int64, int64, string) error
}
type CurrentUser func(*http.Request) (int64, bool)
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
type Handler struct {
	store       Store
	currentUser CurrentUser
	authorizer  Authorizer
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
