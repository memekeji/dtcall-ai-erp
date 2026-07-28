package auth

import (
	"context"
	"strings"
	"testing"
)

func TestNewDataScopePreservesLegacyDepartmentVisibility(t *testing.T) {
	scope := NewDataScope(UserAccessContext{
		UserID: 7, DepartmentID: 4, AuthDepartmentID: 8,
		AuthDepartmentIDs: "8, 9,invalid,9", ChildDepartmentIDs: "10,11",
	})

	if scope.Scope != DataScopeDepartment || scope.CanViewAll || !scope.CanViewDepartment || !scope.CanViewSelf {
		t.Fatalf("unexpected department scope flags: %#v", scope)
	}
	want := []int64{8, 9, 10, 11}
	if len(scope.VisibleDepartmentIDs) != len(want) {
		t.Fatalf("unexpected visible departments: %#v", scope.VisibleDepartmentIDs)
	}
	for index := range want {
		if scope.VisibleDepartmentIDs[index] != want[index] {
			t.Fatalf("unexpected visible departments: %#v", scope.VisibleDepartmentIDs)
		}
	}
	if !scope.CanAccess(7, 99) || !scope.CanAccess(99, 10) || scope.CanAccess(99, 12) {
		t.Fatalf("legacy owner and department checks were not preserved: %#v", scope)
	}
}

func TestNewDataScopeFallsBackToPrimaryDepartmentAndSelf(t *testing.T) {
	departmentScope := NewDataScope(UserAccessContext{UserID: 7, DepartmentID: 4})
	if departmentScope.Scope != DataScopeSelfAndDepartment || !departmentScope.CanAccess(99, 4) {
		t.Fatalf("primary department fallback is missing: %#v", departmentScope)
	}

	selfScope := NewDataScope(UserAccessContext{UserID: 7})
	if selfScope.Scope != DataScopeSelf || !selfScope.CanAccess(7, 99) || selfScope.CanAccess(8, 0) {
		t.Fatalf("self-only fallback is incorrect: %#v", selfScope)
	}
}

func TestNewDataScopeAllowsEverythingForSuperuser(t *testing.T) {
	scope := NewDataScope(UserAccessContext{UserID: 1, IsSuperuser: true})
	if scope.Scope != DataScopeAll || !scope.CanViewAll || !scope.CanAccess(99, 999) {
		t.Fatalf("superuser must have unrestricted data scope: %#v", scope)
	}
}

func TestMySQLDataScopeRepositoryReadsLegacyAdminFields(t *testing.T) {
	db := &fakeQueryRowDB{row: fakeRow{values: []any{int64(7), int64(4), int64(8), "8,9", "10", int64(1)}}}
	repository := NewMySQLDataScopeRepository(db)

	scope, err := repository.Get(context.Background(), 7)
	if err != nil {
		t.Fatalf("get data scope: %v", err)
	}
	if len(db.args) != 1 || db.args[0] != int64(7) || !strings.Contains(db.query, "auth_dids") || !strings.Contains(db.query, "son_dids") {
		t.Fatalf("unexpected legacy data scope query: %q %#v", db.query, db.args)
	}
	if scope.Scope != DataScopeAll || !scope.CanViewAll {
		t.Fatalf("database superuser scope was not preserved: %#v", scope)
	}
}
