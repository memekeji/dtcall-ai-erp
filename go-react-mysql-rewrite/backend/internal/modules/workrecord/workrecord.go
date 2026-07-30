package workrecord

import (
	"context"
	"net/http"
)

type Record struct {
	ID         int64   `json:"id"`
	Title      string  `json:"title"`
	Content    string  `json:"content"`
	WorkType   string  `json:"work_type"`
	WorkDate   string  `json:"work_date"`
	StartTime  string  `json:"start_time"`
	EndTime    string  `json:"end_time"`
	Duration   float64 `json:"duration"`
	Progress   int     `json:"progress"`
	Difficulty int     `json:"difficulty"`
	Result     string  `json:"result"`
	Problem    string  `json:"problem"`
	NextPlan   string  `json:"next_plan"`
}
type Input struct {
	Title, Content, WorkType, WorkDate, StartTime, EndTime, Result, Problem, NextPlan string
	Duration                                                                          float64
	Progress, Difficulty                                                              int
}
type Filter struct{ Search, WorkType, DateFrom, DateTo string }
type Store interface {
	List(context.Context, int64, Filter) ([]Record, int, error)
	Create(context.Context, int64, Input) (Record, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	authorizer  Authorizer
	currentUser CurrentUser
}
type Option func(*Handler)

func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func NewHandler(store Store, options ...Option) Handler {
	handler := Handler{store: store}
	for _, option := range options {
		option(&handler)
	}
	return handler
}
