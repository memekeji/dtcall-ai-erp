package auth

import (
	"context"
	"strings"
	"testing"
)

type fakeMenuRows struct {
	values [][]any
	index  int
}

func (rows *fakeMenuRows) Next() bool { return rows.index < len(rows.values) }
func (rows *fakeMenuRows) Scan(dest ...any) error {
	row := rows.values[rows.index]
	rows.index++
	for index, value := range row {
		switch target := dest[index].(type) {
		case *int64:
			*target = value.(int64)
		case *int:
			*target = value.(int)
		case *string:
			*target = value.(string)
		}
	}
	return nil
}
func (rows *fakeMenuRows) Err() error   { return nil }
func (rows *fakeMenuRows) Close() error { return nil }

type fakeMenuDB struct {
	query string
	rows  menuRows
}

func (db *fakeMenuDB) QueryContext(ctx context.Context, query string, args ...any) (menuRows, error) {
	db.query = query
	return db.rows, nil
}

func TestMySQLMenuRepositoryReadsEnabledLegacyMenus(t *testing.T) {
	db := &fakeMenuDB{rows: &fakeMenuRows{values: [][]any{
		{int64(1), int64(0), "系统管理", "javascript:;", "system", 1},
		{int64(2), int64(1), "角色管理", "/user/group/", "role", 2},
	}}}
	repository := NewMySQLMenuRepository(db, map[string]string{"/user/group/": "view_role"})
	menus, err := repository.List(context.Background())
	if err != nil {
		t.Fatalf("list menus: %v", err)
	}
	if len(menus) != 2 || menus[1].Permission != "view_role" || menus[1].ParentID != 1 {
		t.Fatalf("unexpected menu rows: %#v", menus)
	}
	if !strings.Contains(db.query, "system_menu") || !strings.Contains(db.query, "system_module") || !strings.Contains(db.query, "is_active = 1") {
		t.Fatalf("menu query must filter enabled legacy modules: %q", db.query)
	}
}
