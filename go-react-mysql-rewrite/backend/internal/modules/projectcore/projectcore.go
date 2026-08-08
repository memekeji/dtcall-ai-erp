package projectcore

import (
	"context"
	"net/http"
)

type Project struct {
	ID              int64  `json:"id"`
	Name            string `json:"name"`
	Code            string `json:"code"`
	Description     string `json:"description"`
	CategoryID      int64  `json:"category_id"`
	CategoryName    string `json:"category_name"`
	CustomerID      int64  `json:"customer_id"`
	CustomerName    string `json:"customer_name"`
	ManagerID       int64  `json:"manager_id"`
	ManagerName     string `json:"manager_name"`
	DepartmentID    int64  `json:"department_id"`
	DepartmentName  string `json:"department_name"`
	StartDate       string `json:"start_date"`
	EndDate         string `json:"end_date"`
	Budget          string `json:"budget"`
	ActualCost      string `json:"actual_cost"`
	Status          int    `json:"status"`
	Priority        int    `json:"priority"`
	Progress        int    `json:"progress"`
	StatusDisplay   string `json:"status_display"`
	PriorityDisplay string `json:"priority_display"`
	IsOverdue       bool   `json:"is_overdue"`
	DaysRemaining   int    `json:"days_remaining"`
	TaskTotal       int    `json:"task_total"`
	TaskCompleted   int    `json:"task_completed"`
	TaskProgress    int    `json:"task_in_progress"`
	CreateTime      string `json:"create_time"`
}

type Input struct {
	Name, Code, Description, StartDate, EndDate, Budget, ActualCost string
	CategoryID, CustomerID, ManagerID, DepartmentID                 int64
	Priority, Status, Progress                                      int
	MemberIDs                                                       []int64
}

type Filter struct {
	Search                            string
	Status                            int
	CategoryID, ManagerID, CustomerID int64
	Page, Limit                       int
}

type Store interface {
	List(context.Context, int64, Filter) ([]Project, int, error)
	Detail(context.Context, int64, int64) (Project, []Member, error)
	Create(context.Context, int64, Input) (Project, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
}

type Member struct {
	ID       int64  `json:"id"`
	Name     string `json:"name"`
	Username string `json:"username"`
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
