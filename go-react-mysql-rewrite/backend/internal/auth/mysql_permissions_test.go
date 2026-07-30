package auth

import (
	"context"
	"strings"
	"testing"
)

type fakePermissionRows struct {
	values []string
	index  int
}

func (rows *fakePermissionRows) Next() bool { return rows.index < len(rows.values) }
func (rows *fakePermissionRows) Scan(dest ...any) error {
	*(dest[0].(*string)) = rows.values[rows.index]
	rows.index++
	return nil
}
func (rows *fakePermissionRows) Err() error   { return nil }
func (rows *fakePermissionRows) Close() error { return nil }

type fakePermissionDB struct {
	query string
	args  []any
	rows  permissionRows
}

func (db *fakePermissionDB) QueryContext(ctx context.Context, query string, args ...any) (permissionRows, error) {
	db.query = query
	db.args = args
	return db.rows, nil
}

func TestMySQLPermissionRepositoryUnionsDirectAndEnabledRolePermissions(t *testing.T) {
	db := &fakePermissionDB{rows: &fakePermissionRows{values: []string{"user.view_role", "customer.view_customer", "user.view_role"}}}
	repo := NewMySQLPermissionRepository(db)
	codes, err := repo.ListCodes(context.Background(), 7)
	if err != nil {
		t.Fatalf("list permission codes: %v", err)
	}
	if len(codes) != 2 || codes[0] != "customer.view_customer" || codes[1] != "user.view_role" {
		t.Fatalf("unexpected codes: %#v", codes)
	}
	if !strings.Contains(db.query, "is_superuser") || !strings.Contains(db.query, "mimu_admin_groups") || !strings.Contains(db.query, "department_group") || !strings.Contains(db.query, "mimu_admin_user_permissions") || !strings.Contains(db.query, "user_groupextension") {
		t.Fatalf("missing legacy permission sources: %q", db.query)
	}
	if len(db.args) != 4 || db.args[0] != int64(7) || db.args[1] != int64(7) || db.args[2] != int64(7) || db.args[3] != int64(7) {
		t.Fatalf("unexpected user args: %#v", db.args)
	}
}
