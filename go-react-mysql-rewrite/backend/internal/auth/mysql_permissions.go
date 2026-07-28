package auth

import (
	"context"
	"database/sql"
	"sort"
)

type permissionRows interface {
	Next() bool
	Scan(dest ...any) error
	Err() error
	Close() error
}

type permissionQueryDB interface {
	QueryContext(ctx context.Context, query string, args ...any) (permissionRows, error)
}

type MySQLPermissionRepository struct {
	db permissionQueryDB
}

func NewMySQLPermissionRepository(db permissionQueryDB) MySQLPermissionRepository {
	return MySQLPermissionRepository{db: db}
}

func NewMySQLPermissionRepositoryFromDB(db *sql.DB) MySQLPermissionRepository {
	return NewMySQLPermissionRepository(permissionSQLDBAdapter{db: db})
}

type permissionSQLDBAdapter struct {
	db *sql.DB
}

func (adapter permissionSQLDBAdapter) QueryContext(ctx context.Context, query string, args ...any) (permissionRows, error) {
	return adapter.db.QueryContext(ctx, query, args...)
}

func (repository MySQLPermissionRepository) ListCodes(ctx context.Context, userID int64) ([]string, error) {
	const query = `
WITH user_groups AS (
    SELECT group_id FROM mimu_admin_groups WHERE admin_id = ?
    UNION
    SELECT department_group.group_id
    FROM department_group
    INNER JOIN mimu_admin ON mimu_admin.did = department_group.department_id
    WHERE mimu_admin.id = ?
), permission_ids AS (
    SELECT permission_id FROM mimu_admin_user_permissions WHERE admin_id = ?
    UNION
    SELECT auth_group_permissions.permission_id
    FROM auth_group_permissions
    INNER JOIN user_groups ON user_groups.group_id = auth_group_permissions.group_id
    LEFT JOIN user_groupextension ON user_groupextension.group_id = user_groups.group_id
    WHERE COALESCE(user_groupextension.status, 1) = 1
)
SELECT '*' FROM mimu_admin WHERE id = ? AND is_superuser = 1
UNION
SELECT CONCAT(django_content_type.app_label, '.', auth_permission.codename)
FROM permission_ids
INNER JOIN auth_permission ON auth_permission.id = permission_ids.permission_id
INNER JOIN django_content_type ON django_content_type.id = auth_permission.content_type_id`

	rows, err := repository.db.QueryContext(ctx, query, userID, userID, userID, userID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	unique := make(map[string]struct{})
	for rows.Next() {
		var code string
		if err := rows.Scan(&code); err != nil {
			return nil, err
		}
		if code != "" {
			unique[code] = struct{}{}
		}
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}

	codes := make([]string, 0, len(unique))
	for code := range unique {
		codes = append(codes, code)
	}
	sort.Strings(codes)
	return codes, nil
}
