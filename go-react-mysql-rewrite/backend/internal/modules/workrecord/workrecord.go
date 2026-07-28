package workrecord

import (
	"context"
	"net/http"
)

type Record struct {
	ID                                                     int64 `json:"id"`
	Title, Content, WorkType, WorkDate, StartTime, EndTime string
	Duration                                               float64 `json:"duration"`
	Progress, Difficulty                                   int
	Result, Problem, NextPlan                              string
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
