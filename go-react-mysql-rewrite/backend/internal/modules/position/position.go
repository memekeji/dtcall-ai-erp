package position

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var ErrNotFound = errors.New("position not found")

type Position struct {
	ID           int64
	Title        string
	DepartmentID int64
	Description  string
	Sort         int
	Status       int
	CreatedAt    time.Time
	UpdatedAt    time.Time
}

type PositionInput struct {
	Title        string
	DepartmentID int64
	Description  string
	Sort         int
	Status       int
}

type ListFilter struct {
	Keyword  string
	Status   *int
	Page     int
	PageSize int
}

type Store interface {
	List(ctx context.Context, filter ListFilter) ([]Position, int64, error)
	Get(ctx context.Context, id int64) (Position, error)
	Create(ctx context.Context, input PositionInput) (Position, error)
	Update(ctx context.Context, id int64, input PositionInput) error
	Delete(ctx context.Context, id int64) error
	SetStatus(ctx context.Context, id int64, status int) error
}

type Authorizer interface {
	Require(permission string, next http.Handler) http.Handler
}
