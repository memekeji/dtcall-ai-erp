package oaschedule

import (
	"context"
	"net/http"
	"time"
)

type Schedule struct {
	ID               int64   `json:"id"`
	Title            string  `json:"title"`
	StartTime        string  `json:"start_time"`
	EndTime          string  `json:"end_time"`
	LaborTime        float64 `json:"labor_time"`
	LaborType        int     `json:"labor_type"`
	LaborTypeDisplay string  `json:"labor_type_display"`
	CategoryID       int64   `json:"cid"`
	TaskID           int64   `json:"tid"`
	Content          string  `json:"content"`
	WorkCategory     string  `json:"work_cate"`
	Task             string  `json:"task"`
	Project          string  `json:"project"`
}

type Input struct {
	Title, Content     string
	StartTime, EndTime time.Time
	LaborType          int
	CategoryID, TaskID int64
}

type Filter struct {
	Search, DateFrom, DateTo string
	LaborType                int
}

type Store interface {
	List(context.Context, int64, Filter) ([]Schedule, int, error)
	Detail(context.Context, int64, int64) (Schedule, error)
	Create(context.Context, int64, Input) (Schedule, error)
	Delete(context.Context, int64, int64) error
}

type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	currentUser CurrentUser
	clock       func() time.Time
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithClock(value func() time.Time) Option  { return func(h *Handler) { h.clock = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store, clock: time.Now}
	for _, option := range options {
		option(&h)
	}
	return h
}
