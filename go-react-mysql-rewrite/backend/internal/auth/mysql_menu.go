package auth

import (
	"context"
	"database/sql"
	"strings"
)

type menuRows interface {
	Next() bool
	Scan(dest ...any) error
	Err() error
	Close() error
}

type menuQueryDB interface {
	QueryContext(ctx context.Context, query string, args ...any) (menuRows, error)
}

type MySQLMenuRepository struct {
	db          menuQueryDB
	permissions map[string]string
}

func NewMySQLMenuRepository(db menuQueryDB, permissions map[string]string) MySQLMenuRepository {
	return MySQLMenuRepository{db: db, permissions: permissions}
}

func NewMySQLMenuRepositoryFromDB(db *sql.DB, permissions map[string]string) MySQLMenuRepository {
	return NewMySQLMenuRepository(menuSQLDBAdapter{db: db}, permissions)
}

type menuSQLDBAdapter struct{ db *sql.DB }

func (adapter menuSQLDBAdapter) QueryContext(ctx context.Context, query string, args ...any) (menuRows, error) {
	return adapter.db.QueryContext(ctx, query, args...)
}

func (repository MySQLMenuRepository) List(ctx context.Context) ([]MenuNode, error) {
	const query = `SELECT system_menu.id, COALESCE(system_menu.pid_id, 0), system_menu.title, system_menu.src, system_menu.icon, system_menu.sort
FROM system_menu INNER JOIN system_module ON system_module.id = system_menu.module_id
WHERE system_menu.status = 1 AND system_module.is_active = 1 ORDER BY system_menu.sort, system_menu.id`
	rows, err := repository.db.QueryContext(ctx, query)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	menus := []MenuNode{}
	for rows.Next() {
		var menu MenuNode
		if err := rows.Scan(&menu.ID, &menu.ParentID, &menu.Title, &menu.Src, &menu.Icon, &menu.Sort); err != nil {
			return nil, err
		}
		menu.Permission = repository.permissionFor(menu.Src)
		menus = append(menus, menu)
	}
	return menus, rows.Err()
}

func (repository MySQLMenuRepository) permissionFor(src string) string {
	if code := repository.permissions[src]; code != "" {
		return code
	}
	if code := repository.permissions[strings.TrimRight(src, "/")+"/"]; code != "" {
		return code
	}
	return ""
}
