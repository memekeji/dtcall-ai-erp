package approvalflow

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, filter Filter) ([]Flow, int, error) {
	where, args := "", []any{}
	if filter.Search != "" {
		where = " WHERE f.name LIKE ? OR f.code LIKE ?"
		value := "%" + filter.Search + "%"
		args = append(args, value, value)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM basedata_approval_flow f"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, "SELECT f.id,f.name,f.code,f.description,f.approval_type_id,COALESCE(t.name,''),f.is_active,DATE_FORMAT(f.created_at,'%Y-%m-%d %H:%i:%s') FROM basedata_approval_flow f LEFT JOIN basedata_approval_type t ON t.id=f.approval_type_id"+where+" ORDER BY f.created_at DESC, f.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Flow{}
	for rows.Next() {
		var item Flow
		if err := rows.Scan(&item.ID, &item.Name, &item.Code, &item.Description, &item.ApprovalTypeID, &item.ApprovalTypeName, &item.Active, &item.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) Create(ctx context.Context, input Input) (Flow, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO basedata_approval_flow (name,code,description,approval_type_id,is_active,form_fields,created_at) VALUES (?,?,?,?,?,'[]',NOW(6))", input.Name, input.Code, input.Description, input.ApprovalTypeID, input.Active)
	if err != nil {
		return Flow{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Flow{}, err
	}
	return Flow{ID: id, Name: input.Name, Code: input.Code}, nil
}

func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	result, err := s.db.ExecContext(ctx, "UPDATE basedata_approval_flow SET name=?,code=?,description=?,approval_type_id=?,is_active=? WHERE id=?", input.Name, input.Code, input.Description, input.ApprovalTypeID, input.Active, id)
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
	result, err := s.db.ExecContext(ctx, "DELETE FROM basedata_approval_flow WHERE id=?", id)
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
