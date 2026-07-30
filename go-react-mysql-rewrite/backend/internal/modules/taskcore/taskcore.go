package taskcore

import (
	"context"
	"errors"
	"net/http"
)

var errNotFound = errors.New("not found")

type Task struct {
	ID              int64   `json:"id"`
	Title           string  `json:"title"`
	Description     string  `json:"description"`
	Status          int     `json:"status"`
	StatusDisplay   string  `json:"status_display"`
	Priority        int     `json:"priority"`
	PriorityDisplay string  `json:"priority_display"`
	Progress        int     `json:"progress"`
	ProjectID       int64   `json:"project_id"`
	ProjectName     string  `json:"project_name"`
	AssigneeID      int64   `json:"assignee_id"`
	AssigneeName    string  `json:"assignee_name"`
	CreatorID       int64   `json:"creator_id"`
	CreatorName     string  `json:"creator_name"`
	StartDate       string  `json:"start_date"`
	EndDate         string  `json:"end_date"`
	EstimatedHours  float64 `json:"estimated_hours"`
	ActualHours     float64 `json:"actual_hours"`
	IsOverdue       bool    `json:"is_overdue"`
	CreateTime      string  `json:"create_time"`
}

type TaskInput struct {
	Title, Description, StartDate, EndDate string
	ProjectID, AssigneeID                  int64
	ParticipantIDs                         []int64
	EstimatedHours                         float64
	Priority, Status, Progress             int
}

type TaskFilter struct {
	Status, Priority      int
	ProjectID, AssigneeID int64
	Search, Tab           string
	Page, Limit           int
}

type WorkHour struct {
	ID          int64   `json:"id"`
	TaskID      int64   `json:"task_id"`
	TaskTitle   string  `json:"task_title"`
	ProjectName string  `json:"project_name"`
	UserID      int64   `json:"user_id"`
	UserName    string  `json:"user_name"`
	WorkDate    string  `json:"work_date"`
	Hours       float64 `json:"hours"`
	Description string  `json:"description"`
	CreateTime  string  `json:"create_time"`
}

type WorkHourInput struct {
	TaskID, UserID        int64
	WorkDate, Description string
	Hours                 float64
}

type WorkHourFilter struct {
	TaskID, UserID     int64
	StartDate, EndDate string
	Page, Limit        int
}

type Store interface {
	ListTasks(context.Context, int64, TaskFilter) ([]Task, int, error)
	DetailTask(context.Context, int64, int64) (Task, error)
	CreateTask(context.Context, int64, TaskInput) (Task, error)
	UpdateTask(context.Context, int64, int64, TaskInput) error
	DeleteTask(context.Context, int64, int64) error
	ListWorkHours(context.Context, int64, WorkHourFilter) ([]WorkHour, int, error)
	CreateWorkHour(context.Context, int64, WorkHourInput) (WorkHour, error)
	UpdateWorkHour(context.Context, int64, int64, WorkHourInput) error
	DeleteWorkHour(context.Context, int64, int64) error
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
