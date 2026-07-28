package department

import (
	"context"
	"database/sql"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context) ([]Department, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,name,COALESCE(code,''),COALESCE(phone,''),COALESCE(description,''),pid,COALESCE(manager_id,0),sort,status,level,is_active FROM department_department ORDER BY sort,id")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Department{}
	for rows.Next() {
		v, e := scanDepartment(rows)
		if e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Department, error) {
	v, e := scanDepartment(s.db.QueryRowContext(ctx, "SELECT id,name,COALESCE(code,''),COALESCE(phone,''),COALESCE(description,''),pid,COALESCE(manager_id,0),sort,status,level,is_active FROM department_department WHERE id=?", id))
	if errors.Is(e, sql.ErrNoRows) {
		return Department{}, ErrNotFound
	}
	return v, e
}
func (s MySQLStore) Create(ctx context.Context, v Input) (Department, error) {
	r, e := s.db.ExecContext(ctx, "INSERT INTO department_department (name,code,pid,manager_id,phone,description,sort,status,level,is_active,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,0,?,NOW(),NOW())", v.Name, v.Code, v.ParentID, nullID(v.ManagerID), v.Phone, v.Remark, v.Sort, v.Status, v.Status == 1)
	if e != nil {
		return Department{}, e
	}
	id, e := r.LastInsertId()
	if e != nil {
		return Department{}, e
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) Update(ctx context.Context, id int64, v Input) error {
	r, e := s.db.ExecContext(ctx, "UPDATE department_department SET name=?,code=?,pid=?,manager_id=?,phone=?,description=?,sort=?,status=?,is_active=?,update_time=NOW() WHERE id=?", v.Name, v.Code, v.ParentID, nullID(v.ManagerID), v.Phone, v.Remark, v.Sort, v.Status, v.Status == 1, id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func (s MySQLStore) HasChildren(ctx context.Context, id int64) (bool, error) {
	var n int
	e := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM department_department WHERE pid=?", id).Scan(&n)
	return n > 0, e
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM department_department WHERE id=?", id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func (s MySQLStore) SetStatus(ctx context.Context, id int64, status int) error {
	r, e := s.db.ExecContext(ctx, "UPDATE department_department SET status=?,is_active=?,update_time=NOW() WHERE id=?", status, status == 1, id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func (s MySQLStore) Employees(ctx context.Context, id int64) ([]Employee, error) {
	return s.people(ctx, "SELECT id,name,username,COALESCE(mobile,''),COALESCE(position_name,''),COALESCE(job_number,'') FROM mimu_admin WHERE did=? AND status=1", id)
}
func (s MySQLStore) Managers(ctx context.Context, id int64) ([]Employee, error) {
	if id == 0 {
		return s.people(ctx, "SELECT id,name,username,COALESCE(mobile,''),COALESCE(position_name,''),COALESCE(job_number,'') FROM mimu_admin WHERE status=1")
	}
	return s.Employees(ctx, id)
}
func (s MySQLStore) ManagerPhone(ctx context.Context, id int64) (string, error) {
	var p string
	e := s.db.QueryRowContext(ctx, "SELECT COALESCE(mobile,'') FROM mimu_admin WHERE id=?", id).Scan(&p)
	return p, e
}
func (s MySQLStore) people(ctx context.Context, q string, args ...any) ([]Employee, error) {
	rows, e := s.db.QueryContext(ctx, q, args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Employee{}
	for rows.Next() {
		var v Employee
		if e = rows.Scan(&v.ID, &v.Name, &v.Username, &v.Mobile, &v.PositionName, &v.JobNumber); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}

type scanner interface{ Scan(...any) error }

func scanDepartment(s scanner) (Department, error) {
	var v Department
	var a bool
	e := s.Scan(&v.ID, &v.Name, &v.Code, &v.Phone, &v.Remark, &v.ParentID, &v.ManagerID, &v.Sort, &v.Status, &v.Level, &a)
	v.Active = a
	return v, e
}
func nullID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
