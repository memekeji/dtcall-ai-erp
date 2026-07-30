package personaldashboard

import (
	"context"
	"net/http"
	"time"
)

type Stats struct {
	TotalTasks     int `json:"total_tasks"`
	CompletedTasks int `json:"completed_tasks"`
	PendingTasks   int `json:"pending_tasks"`
	TotalNotes     int `json:"total_notes"`
}

type WorkRecord struct {
	ID        int64  `json:"id"`
	Title     string `json:"title"`
	Content   string `json:"content"`
	StartTime string `json:"start_time"`
}

type Task struct {
	ID          int64   `json:"id"`
	Title       string  `json:"title"`
	Description string  `json:"description"`
	Priority    int     `json:"priority"`
	Status      string  `json:"status"`
	DueDate     *string `json:"due_date"`
}

type Note struct {
	ID        int64  `json:"id"`
	Title     string `json:"title"`
	Content   string `json:"content"`
	Category  string `json:"category"`
	Important bool   `json:"is_important"`
}

type Dashboard struct {
	Stats        Stats        `json:"stats"`
	TodayRecords []WorkRecord `json:"today_records"`
	PendingTasks []Task       `json:"pending_tasks"`
	RecentNotes  []Note       `json:"recent_notes"`
}

type Store interface {
	Load(context.Context, int64, time.Time) (Dashboard, error)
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
	handler := Handler{store: store, clock: time.Now}
	for _, option := range options {
		option(&handler)
	}
	return handler
}
