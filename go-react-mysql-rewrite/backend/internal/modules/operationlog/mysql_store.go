package operationlog

import (
	"context"
	"database/sql"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Log, int64, error) {
	where, args := where(f)
	var total int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM system_operation_log l LEFT JOIN mimu_admin a ON a.id=l.user_id"+where, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	rows, err := s.db.QueryContext(ctx, `SELECT l.id,COALESCE(a.username,'Unknown'),l.action,l.ip,COALESCE(l.content,''),l.create_time FROM system_operation_log l LEFT JOIN mimu_admin a ON a.id=l.user_id`+where+` ORDER BY l.create_time DESC LIMIT ? OFFSET ?`, queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Log{}
	for rows.Next() {
		var item Log
		if err = rows.Scan(&item.ID, &item.Username, &item.Action, &item.IP, &item.Details, &item.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, total, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Log, error) {
	var item Log
	err := s.db.QueryRowContext(ctx, `SELECT l.id,COALESCE(a.username,'Unknown'),l.action,l.ip,COALESCE(l.content,''),l.create_time FROM system_operation_log l LEFT JOIN mimu_admin a ON a.id=l.user_id WHERE l.id=?`, id).Scan(&item.ID, &item.Username, &item.Action, &item.IP, &item.Details, &item.CreatedAt)
	if err == sql.ErrNoRows {
		return Log{}, ErrNotFound
	}
	return item, err
}
func where(f Filter) (string, []any) {
	terms, args := []string{}, []any{}
	if f.Keyword != "" {
		terms = append(terms, "(a.username LIKE ? OR l.ip LIKE ? OR l.content LIKE ?)")
		for i := 0; i < 3; i++ {
			args = append(args, "%"+f.Keyword+"%")
		}
	}
	if f.Action != "" {
		terms = append(terms, "l.action=?")
		args = append(args, f.Action)
	}
	if len(terms) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(terms, " AND "), args
}

var _ Store = MySQLStore{}
