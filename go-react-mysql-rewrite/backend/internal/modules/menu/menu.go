package menu

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var ErrNotFound = errors.New("menu not found")

type Menu struct {
	ID, ParentID, ModuleID int64
	Title, Src, Icon       string
	Sort, Status           int
	CreatedAt, UpdatedAt   time.Time
}
type Filter struct {
	Page, Limit int
	Keyword     string
	Status      *int
}
type Store interface {
	List(context.Context, Filter) ([]Menu, int64, error)
	Get(context.Context, int64) (Menu, error)
}
type Permission struct {
	ID                           int64
	Name, Codename, FullCodename string
	Checked                      bool
}
type PermissionStore interface {
	Permissions(context.Context, string, int64, int64) ([]Permission, error)
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
