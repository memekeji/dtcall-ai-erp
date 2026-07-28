package role

import (
	"context"
	"errors"
	"net/http"
)

var ErrNotFound = errors.New("role not found")

type Role struct {
	ID                int64
	Name, Description string
	Active            bool
	Departments       []string
}
type RoleInput struct {
	Name, Description string
	Active            bool
}
type ListFilter struct {
	Page, Limit int
	Keyword     string
	Active      *bool
}
type Store interface {
	List(context.Context, ListFilter) ([]Role, int64, error)
	Get(context.Context, int64) (Role, error)
	Create(context.Context, RoleInput) (Role, error)
	Update(context.Context, int64, RoleInput) error
	Delete(context.Context, int64) error
	SetStatus(context.Context, int64, bool) error
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
