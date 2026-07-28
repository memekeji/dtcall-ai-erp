package department

import (
	"context"
	"errors"
	"net/http"
)

var ErrNotFound = errors.New("department not found")

type Department struct {
	ID                                                           int64
	Name, Code, Phone, Remark, LeaderName, LeaderPhone, RolesCSV string
	ParentID, ManagerID                                          int64
	Sort, Status, Level                                          int
	Active                                                       bool
}
type Employee struct {
	ID                                              int64
	Name, Username, Mobile, PositionName, JobNumber string
}
type Input struct {
	Name, Code, Phone, Remark string
	ParentID, ManagerID       int64
	Sort, Status              int
}
type Store interface {
	List(context.Context) ([]Department, error)
	Get(context.Context, int64) (Department, error)
	Create(context.Context, Input) (Department, error)
	Update(context.Context, int64, Input) error
	HasChildren(context.Context, int64) (bool, error)
	Delete(context.Context, int64) error
	SetStatus(context.Context, int64, int) error
	Employees(context.Context, int64) ([]Employee, error)
	Managers(context.Context, int64) ([]Employee, error)
	ManagerPhone(context.Context, int64) (string, error)
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
