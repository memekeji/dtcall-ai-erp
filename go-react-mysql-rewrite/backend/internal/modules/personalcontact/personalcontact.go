package personalcontact

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var ErrNotFound = errors.New("personal contact not found")

type Contact struct {
	ID        int64     `json:"id"`
	Name      string    `json:"name"`
	Company   string    `json:"company"`
	Position  string    `json:"position"`
	Phone     string    `json:"phone"`
	Mobile    string    `json:"mobile"`
	Email     string    `json:"email"`
	Address   string    `json:"address"`
	Notes     string    `json:"notes"`
	Tags      string    `json:"tags"`
	Important bool      `json:"is_important"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}

type Input struct {
	Name, Company, Position, Phone, Mobile, Email, Address, Notes, Tags string
	Important                                                           bool
}

type Store interface {
	List(context.Context, int64, string) ([]Contact, int, error)
	Create(context.Context, int64, Input) (Contact, error)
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
