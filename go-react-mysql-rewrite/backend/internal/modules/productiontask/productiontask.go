package productiontask

import (
	"context"
	"net/http"
)

type Task struct {
	ID                 int64   `json:"id"`
	PlanID             int64   `json:"plan_id"`
	PlanName           string  `json:"plan_name"`
	Name               string  `json:"name"`
	Code               string  `json:"code"`
	ProcedureID        int64   `json:"procedure_id"`
	ProcedureName      string  `json:"procedure_name"`
	EquipmentID        int64   `json:"equipment_id"`
	EquipmentName      string  `json:"equipment_name"`
	AssigneeID         int64   `json:"assignee_id"`
	AssigneeName       string  `json:"assignee_name"`
	Quantity           string  `json:"quantity"`
	CompletedQuantity  string  `json:"completed_quantity"`
	QualifiedQuantity  string  `json:"qualified_quantity"`
	DefectiveQuantity  string  `json:"defective_quantity"`
	CompletionRate     float64 `json:"completion_rate"`
	PlanStartTime      string  `json:"plan_start_time"`
	PlanEndTime        string  `json:"plan_end_time"`
	ActualStartTime    string  `json:"actual_start_time"`
	ActualEndTime      string  `json:"actual_end_time"`
	Status             int     `json:"status"`
	StatusDisplay      string  `json:"status_display"`
	Description        string  `json:"description"`
	SuspendReason      string  `json:"suspend_reason"`
	CreateTime         string  `json:"create_time"`
}

type Input struct {
	PlanID, ProcedureID, EquipmentID, AssigneeID int64
	Name, Code, Quantity                         string
	PlanStartTime, PlanEndTime, Description      string
	Status                                       int
}
type Filter struct {
	Search string
	Status int
	AssigneeID, EquipmentID int64
	Page, Limit int
}
type Store interface {
	List(context.Context, Filter) ([]Task, int, error)
	Create(context.Context, int64, Input) (Task, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
	Transition(context.Context, int64, int64, string, string) error
}
type CurrentUser func(*http.Request) (int64, bool)
type Authorizer interface { Require(string, http.Handler) http.Handler }
type Handler struct { store Store; currentUser CurrentUser; authorizer Authorizer }
type Option func(*Handler)
func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithAuthorizer(value Authorizer) Option { return func(h *Handler) { h.authorizer = value } }
func NewHandler(store Store, options ...Option) Handler { h := Handler{store: store}; for _, option := range options { option(&h) }; return h }
