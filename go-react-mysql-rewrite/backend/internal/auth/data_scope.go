package auth

import (
	"context"
	"database/sql"
	"errors"
	"sort"
	"strconv"
	"strings"
)

type DataScopeKind string

const (
	DataScopeAll               DataScopeKind = "all"
	DataScopeDepartment        DataScopeKind = "department"
	DataScopeSelfAndDepartment DataScopeKind = "self_and_department"
	DataScopeSelf              DataScopeKind = "self"
)

type UserAccessContext struct {
	UserID             int64
	DepartmentID       int64
	AuthDepartmentID   int64
	AuthDepartmentIDs  string
	ChildDepartmentIDs string
	IsSuperuser        bool
}

type DataScope struct {
	Scope                DataScopeKind `json:"scope"`
	DepartmentID         int64         `json:"departmentId,omitempty"`
	VisibleDepartmentIDs []int64       `json:"visibleDepartmentIds"`
	CanViewAll           bool          `json:"canViewAll"`
	CanViewDepartment    bool          `json:"canViewDepartment"`
	CanViewSelf          bool          `json:"canViewSelf"`
	userID               int64
}

func NewDataScope(access UserAccessContext) DataScope {
	scope := DataScope{DepartmentID: access.DepartmentID, CanViewSelf: true, userID: access.UserID}
	if access.IsSuperuser {
		scope.Scope = DataScopeAll
		scope.CanViewAll = true
		scope.CanViewDepartment = true
		return scope
	}

	visible := mergeDepartmentIDs(access.AuthDepartmentID, access.AuthDepartmentIDs, access.ChildDepartmentIDs)
	if len(visible) > 0 {
		scope.Scope = DataScopeDepartment
		scope.VisibleDepartmentIDs = visible
		scope.CanViewDepartment = true
		return scope
	}
	if access.DepartmentID > 0 {
		scope.Scope = DataScopeSelfAndDepartment
		scope.VisibleDepartmentIDs = []int64{access.DepartmentID}
		scope.CanViewDepartment = true
		return scope
	}
	scope.Scope = DataScopeSelf
	scope.VisibleDepartmentIDs = []int64{}
	return scope
}

func (scope DataScope) CanAccess(ownerID int64, departmentID int64) bool {
	if scope.CanViewAll || ownerID == scope.userID {
		return true
	}
	if !scope.CanViewDepartment {
		return false
	}
	for _, visibleDepartmentID := range scope.VisibleDepartmentIDs {
		if departmentID == visibleDepartmentID {
			return true
		}
	}
	return false
}

func mergeDepartmentIDs(authDepartmentID int64, values ...string) []int64 {
	unique := make(map[int64]struct{})
	if authDepartmentID > 0 {
		unique[authDepartmentID] = struct{}{}
	}
	for _, value := range values {
		for _, item := range strings.Split(value, ",") {
			id, err := strconv.ParseInt(strings.TrimSpace(item), 10, 64)
			if err == nil && id > 0 {
				unique[id] = struct{}{}
			}
		}
	}
	result := make([]int64, 0, len(unique))
	for id := range unique {
		result = append(result, id)
	}
	sort.Slice(result, func(i, j int) bool { return result[i] < result[j] })
	return result
}

type DataScopeRepository interface {
	Get(ctx context.Context, userID int64) (DataScope, error)
}

type MySQLDataScopeRepository struct {
	db queryRowContext
}

func NewMySQLDataScopeRepository(db queryRowContext) MySQLDataScopeRepository {
	return MySQLDataScopeRepository{db: db}
}

func NewMySQLDataScopeRepositoryFromDB(db *sql.DB) MySQLDataScopeRepository {
	return NewMySQLDataScopeRepository(sqlDBAdapter{db: db})
}

func (repository MySQLDataScopeRepository) Get(ctx context.Context, userID int64) (DataScope, error) {
	const query = `SELECT id, did, auth_did, auth_dids, son_dids, is_superuser
	FROM mimu_admin WHERE id = ? AND status = 1 LIMIT 1`
	access := UserAccessContext{}
	var isSuperuser int64
	err := repository.db.QueryRowContext(ctx, query, userID).Scan(
		&access.UserID,
		&access.DepartmentID,
		&access.AuthDepartmentID,
		&access.AuthDepartmentIDs,
		&access.ChildDepartmentIDs,
		&isSuperuser,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return DataScope{}, ErrUserNotFound
	}
	if err != nil {
		return DataScope{}, err
	}
	access.IsSuperuser = isSuperuser == 1
	return NewDataScope(access), nil
}
