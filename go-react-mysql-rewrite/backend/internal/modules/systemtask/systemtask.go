package systemtask

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var errNotFound = errors.New("system task not found")

type Task struct {
	ID             int64      `json:"id"`
	Name           string     `json:"name"`
	Command        string     `json:"command"`
	CronExpression string     `json:"cron_expression"`
	Description    string     `json:"description"`
	Status         string     `json:"status"`
	LastRunTime    *time.Time `json:"last_run_time,omitempty"`
	NextRunTime    *time.Time `json:"next_run_time,omitempty"`
	RunCount       int        `json:"run_count"`
	ErrorCount     int        `json:"error_count"`
	LastError      string     `json:"last_error"`
	CreatorID      *int64     `json:"creator_id,omitempty"`
	CreatorName    string     `json:"creator_name,omitempty"`
	CreatedAt      time.Time  `json:"created_at"`
	UpdatedAt      time.Time  `json:"updated_at"`
}

type Run struct {
	ID          int64      `json:"id"`
	TaskID      int64      `json:"task_id"`
	Status      string     `json:"status"`
	TriggerType string     `json:"trigger_type"`
	Message     string     `json:"message"`
	StartedAt   time.Time  `json:"started_at"`
	FinishedAt  *time.Time `json:"finished_at,omitempty"`
}

type Query struct {
	Search, Status string
	Page, PageSize int
}
type Page struct {
	Items                 []Task `json:"items"`
	Total, Page, PageSize int
}

type Store interface {
	List(context.Context, Query) (Page, error)
	Get(context.Context, int64) (Task, error)
	Save(context.Context, Task) (Task, error)
	Toggle(context.Context, int64) (Task, error)
	Trigger(context.Context, int64, time.Time) (Run, error)
	ListRuns(context.Context, int64) ([]Run, error)
}

type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
