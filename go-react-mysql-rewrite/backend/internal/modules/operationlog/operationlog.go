package operationlog

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var ErrNotFound = errors.New("operation log not found")

type Log struct {
	ID                            int64
	Username, Action, IP, Details string
	CreatedAt                     time.Time
}
type Filter struct {
	Page, Limit     int
	Keyword, Action string
}
type Store interface {
	List(context.Context, Filter) ([]Log, int64, error)
	Get(context.Context, int64) (Log, error)
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
