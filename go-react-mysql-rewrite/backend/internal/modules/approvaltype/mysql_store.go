package approvaltype

import (
	"context"
	"database/sql"
	"fmt"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, filter Filter) ([]Type, int, error) {
	where, args := "", []any{}
	if filter.Search != "" {
		where = " WHERE name LIKE ? OR code LIKE ?"
		value := "%" + filter.Search + "%"
		args = append(args, value, value)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM basedata_approval_type"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,description,icon,sort_order,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM basedata_approval_type"+where+" ORDER BY sort_order,name LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Type{}
	for rows.Next() {
		var item Type
		if err := rows.Scan(&item.ID, &item.Name, &item.Code, &item.Description, &item.Icon, &item.SortOrder, &item.Active, &item.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, input Input) (Type, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Type{}, err
	}
	defer tx.Rollback()
	var number int
	if err = tx.QueryRowContext(ctx, "SELECT COALESCE(MAX(CAST(SUBSTRING(code,10) AS UNSIGNED)),0) FROM basedata_approval_type WHERE code LIKE 'APPROVAL_%'").Scan(&number); err != nil {
		return Type{}, err
	}
	code := fmt.Sprintf("APPROVAL_%03d", number+1)
	result, err := tx.ExecContext(ctx, "INSERT INTO basedata_approval_type (name,code,description,icon,sort_order,is_active,created_at) VALUES (?,?,?,?,?,?,NOW(6))", input.Name, code, input.Description, input.Icon, input.SortOrder, input.Active)
	if err != nil {
		return Type{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Type{}, err
	}
	if err = tx.Commit(); err != nil {
		return Type{}, err
	}
	return Type{ID: id, Name: input.Name, Code: code}, nil
}
func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	result, err := s.db.ExecContext(ctx, "UPDATE basedata_approval_type SET name=?,description=?,icon=?,sort_order=?,is_active=? WHERE id=?", input.Name, input.Description, input.Icon, input.SortOrder, input.Active, id)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM basedata_approval_type WHERE id=?", id)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
