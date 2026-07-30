package personalnote

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var ErrNotFound = errors.New("personal note not found")

type Note struct {
	ID        int64     `json:"id"`
	Title     string    `json:"title"`
	Content   string    `json:"content"`
	Category  string    `json:"category"`
	Tags      string    `json:"tags"`
	Important bool      `json:"is_important"`
	Private   bool      `json:"is_private"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}
type NoteInput struct {
	Title, Content, Category, Tags string
	Important, Private             bool
}
type ListFilter struct {
	Search, Category string
	Page, Limit      int
}
type Store interface {
	List(context.Context, int64, ListFilter) ([]Note, int, error)
	Create(context.Context, int64, NoteInput) (Note, error)
	Update(context.Context, int64, int64, NoteInput) error
	Delete(context.Context, int64, int64) error
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
type CurrentUser func(*http.Request) (int64, bool)
