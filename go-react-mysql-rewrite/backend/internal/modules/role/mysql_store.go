package role

import (
	"context"
	"database/sql"
	"errors"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, f ListFilter) ([]Role, int64, error) {
	where, args := "", []any{}
	if f.Keyword != "" {
		where = " WHERE g.name LIKE ?"
		args = append(args, "%"+f.Keyword+"%")
	}
	var total int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM auth_group g"+where, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	qargs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	q := `SELECT g.id,g.name,COALESCE(e.description,''),COALESCE(e.status,1),COALESCE(GROUP_CONCAT(DISTINCT d.name ORDER BY d.name SEPARATOR ','),'') FROM auth_group g LEFT JOIN user_groupextension e ON e.group_id=g.id LEFT JOIN department_group dg ON dg.group_id=g.id LEFT JOIN department_department d ON d.id=dg.department_id` + where + ` GROUP BY g.id,g.name,e.description,e.status ORDER BY g.id DESC LIMIT ? OFFSET ?`
	rows, err := s.db.QueryContext(ctx, q, qargs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	out := []Role{}
	for rows.Next() {
		var r Role
		var names string
		var active int
		if err := rows.Scan(&r.ID, &r.Name, &r.Description, &active, &names); err != nil {
			return nil, 0, err
		}
		r.Active = active == 1
		if names != "" {
			r.Departments = strings.Split(names, ",")
		}
		out = append(out, r)
	}
	return out, total, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Role, error) {
	var r Role
	var active int
	err := s.db.QueryRowContext(ctx, `SELECT g.id,g.name,COALESCE(e.description,''),COALESCE(e.status,1) FROM auth_group g LEFT JOIN user_groupextension e ON e.group_id=g.id WHERE g.id=?`, id).Scan(&r.ID, &r.Name, &r.Description, &active)
	if errors.Is(err, sql.ErrNoRows) {
		return Role{}, ErrNotFound
	}
	r.Active = active == 1
	return r, err
}
func (s MySQLStore) Create(ctx context.Context, v RoleInput) (Role, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return Role{}, e
	}
	defer tx.Rollback()
	x, e := tx.ExecContext(ctx, "INSERT INTO auth_group (name) VALUES (?)", v.Name)
	if e != nil {
		return Role{}, e
	}
	id, e := x.LastInsertId()
	if e != nil {
		return Role{}, e
	}
	active := 0
	if v.Active {
		active = 1
	}
	_, e = tx.ExecContext(ctx, "INSERT INTO user_groupextension (group_id,description,status,created_at,updated_at) VALUES (?,?,?,NOW(),NOW())", id, v.Description, active)
	if e != nil {
		return Role{}, e
	}
	if e = tx.Commit(); e != nil {
		return Role{}, e
	}
	return Role{ID: id, Name: v.Name, Description: v.Description, Active: v.Active}, nil
}
func (s MySQLStore) Update(ctx context.Context, id int64, v RoleInput) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	r, e := tx.ExecContext(ctx, "UPDATE auth_group SET name=? WHERE id=?", v.Name, id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	active := 0
	if v.Active {
		active = 1
	}
	_, e = tx.ExecContext(ctx, "INSERT INTO user_groupextension (group_id,description,status,created_at,updated_at) VALUES (?,?,?,NOW(),NOW()) ON DUPLICATE KEY UPDATE description=VALUES(description),status=VALUES(status),updated_at=NOW()", id, v.Description, active)
	if e != nil {
		return e
	}
	return tx.Commit()
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM auth_group WHERE id=?", id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func (s MySQLStore) SetStatus(ctx context.Context, id int64, active bool) error {
	if _, e := s.Get(ctx, id); e != nil {
		return e
	}
	v := 0
	if active {
		v = 1
	}
	_, e := s.db.ExecContext(ctx, "INSERT INTO user_groupextension (group_id,description,status,created_at,updated_at) VALUES (?,'',?,NOW(),NOW()) ON DUPLICATE KEY UPDATE status=VALUES(status),updated_at=NOW()", id, v)
	return e
}

var _ Store = MySQLStore{}
