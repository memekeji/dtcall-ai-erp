package employee

import (
	"context"
	"net/http"
	"time"
)

type Employee struct {
	ID                                                                                  int64
	Username, Name, JobNumber, Mobile, Email, Thumb, DepartmentName, PositionName, Type string
	Status                                                                              int
	EntryAt, CreatedAt, LastLoginAt                                                     time.Time
}
type Filter struct {
	Page, Limit  int
	Keyword      string
	DepartmentID int64
	Status       *int
}
type Store interface {
	List(context.Context, Filter) ([]Employee, int64, error)
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
