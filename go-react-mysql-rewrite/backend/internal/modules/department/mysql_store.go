package department

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"strconv"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context) ([]Department, error) {
	rows, e := s.db.QueryContext(ctx, departmentListQuery+departmentGroupBy+" ORDER BY d.level,d.sort,d.id")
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
	v, e := scanDepartment(s.db.QueryRowContext(ctx, departmentListQuery+" WHERE d.id=?"+departmentGroupBy, id))
	if errors.Is(e, sql.ErrNoRows) {
		return Department{}, ErrNotFound
	}
	return v, e
}
func (s MySQLStore) Create(ctx context.Context, v Input) (Department, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return Department{}, e
	}
	defer func() { _ = tx.Rollback() }()
	code, level, e := createCodeAndLevel(ctx, tx, v.Code, v.ParentID)
	if e != nil {
		return Department{}, e
	}
	r, e := tx.ExecContext(ctx, "INSERT INTO department_department (name,code,pid,manager_id,phone,description,sort,status,level,is_active,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,?,NOW(),NOW())", v.Name, code, v.ParentID, nullID(v.ManagerID), v.Phone, v.Remark, v.Sort, v.Status, level, v.Status == 1)
	if e != nil {
		return Department{}, e
	}
	id, e := r.LastInsertId()
	if e != nil {
		return Department{}, e
	}
	if e = tx.Commit(); e != nil {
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
	e := s.Scan(&v.ID, &v.Name, &v.Code, &v.Phone, &v.Remark, &v.ParentID, &v.ManagerID, &v.Sort, &v.Status, &v.Level, &a, &v.LeaderName, &v.LeaderPhone, &v.RolesCSV)
	v.Active = a
	return v, e
}

const departmentListQuery = `SELECT d.id,d.name,COALESCE(d.code,''),COALESCE(d.phone,''),COALESCE(d.description,''),d.pid,COALESCE(d.manager_id,0),d.sort,d.status,d.level,d.is_active,COALESCE(NULLIF(m.name,''),m.username,''),COALESCE(m.mobile,''),COALESCE(GROUP_CONCAT(DISTINCT g.name ORDER BY g.name SEPARATOR ','),'') FROM department_department d LEFT JOIN mimu_admin m ON m.id=d.manager_id LEFT JOIN department_group dg ON dg.department_id=d.id LEFT JOIN auth_group g ON g.id=dg.group_id`

const departmentGroupBy = ` GROUP BY d.id,d.name,d.code,d.phone,d.description,d.pid,d.manager_id,d.sort,d.status,d.level,d.is_active,m.name,m.username,m.mobile`

func createCodeAndLevel(ctx context.Context, tx *sql.Tx, requested string, parentID int64) (string, int, error) {
	if parentID == 0 {
		rows, err := tx.QueryContext(ctx, "SELECT code FROM department_department WHERE pid=0 FOR UPDATE")
		if err != nil {
			return "", 0, err
		}
		defer rows.Close()
		codes := []string{}
		for rows.Next() {
			var code string
			if err = rows.Scan(&code); err != nil {
				return "", 0, err
			}
			codes = append(codes, code)
		}
		if err = rows.Err(); err != nil {
			return "", 0, err
		}
		if strings.TrimSpace(requested) == "" {
			requested = nextTopLevelCode(codes)
		}
		return requested, 0, nil
	}

	var parentCode string
	var parentLevel int
	err := tx.QueryRowContext(ctx, "SELECT COALESCE(code,''),level FROM department_department WHERE id=? FOR UPDATE", parentID).Scan(&parentCode, &parentLevel)
	if errors.Is(err, sql.ErrNoRows) {
		return "", 0, fmt.Errorf("parent department %d not found", parentID)
	}
	if err != nil {
		return "", 0, err
	}
	if strings.TrimSpace(requested) != "" {
		return requested, parentLevel + 1, nil
	}
	rows, err := tx.QueryContext(ctx, "SELECT COALESCE(code,'') FROM department_department WHERE pid=? FOR UPDATE", parentID)
	if err != nil {
		return "", 0, err
	}
	defer rows.Close()
	codes := []string{}
	for rows.Next() {
		var code string
		if err = rows.Scan(&code); err != nil {
			return "", 0, err
		}
		codes = append(codes, code)
	}
	if err = rows.Err(); err != nil {
		return "", 0, err
	}
	if parentCode == "" {
		return fmt.Sprintf("D%03d001", parentID), parentLevel + 1, nil
	}
	return nextChildCode(parentCode, codes), parentLevel + 1, nil
}

func nextTopLevelCode(codes []string) string {
	maximum := 0
	for _, code := range codes {
		code = strings.TrimSpace(code)
		if len(code) != 4 || !strings.HasPrefix(code, "D") {
			continue
		}
		if value, err := strconv.Atoi(code[1:]); err == nil && value > maximum {
			maximum = value
		}
	}
	return fmt.Sprintf("D%03d", maximum+1)
}

func nextChildCode(parentCode string, codes []string) string {
	maximum := 0
	for _, code := range codes {
		code = strings.TrimSpace(code)
		suffix := strings.TrimPrefix(code, parentCode)
		if len(suffix) != 3 || suffix == code {
			continue
		}
		if value, err := strconv.Atoi(suffix); err == nil && value > maximum {
			maximum = value
		}
	}
	return parentCode + fmt.Sprintf("%03d", maximum+1)
}
func nullID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
