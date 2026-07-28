package employee

import (
	"context"
	"database/sql"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Employee, int64, error) {
	where, args := employeeWhere(f)
	var count int64
	if e := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_admin a"+where, args...).Scan(&count); e != nil {
		return nil, 0, e
	}
	qargs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	q := `SELECT a.id,a.username,a.name,COALESCE(a.job_number,''),COALESCE(a.mobile,''),COALESCE(a.email,''),COALESCE(a.thumb,''),COALESCE(d.name,''),COALESCE(a.position_name,''),COALESCE(a.type,''),a.status,a.entry_time,a.create_time,a.last_login_time FROM mimu_admin a LEFT JOIN department_department d ON d.id=a.did` + where + ` ORDER BY a.id DESC LIMIT ? OFFSET ?`
	rows, e := s.db.QueryContext(ctx, q, qargs...)
	if e != nil {
		return nil, 0, e
	}
	defer rows.Close()
	out := []Employee{}
	for rows.Next() {
		var v Employee
		var entry, created, login int64
		if e = rows.Scan(&v.ID, &v.Username, &v.Name, &v.JobNumber, &v.Mobile, &v.Email, &v.Thumb, &v.DepartmentName, &v.PositionName, &v.Type, &v.Status, &entry, &created, &login); e != nil {
			return nil, 0, e
		}
		v.EntryAt = unix(entry)
		v.CreatedAt = unix(created)
		v.LastLoginAt = unix(login)
		out = append(out, v)
	}
	return out, count, rows.Err()
}
func employeeWhere(f Filter) (string, []any) {
	terms := []string{}
	args := []any{}
	if f.Keyword != "" {
		terms = append(terms, "(a.username LIKE ? OR a.name LIKE ? OR a.job_number LIKE ? OR a.mobile LIKE ?)")
		for i := 0; i < 4; i++ {
			args = append(args, "%"+f.Keyword+"%")
		}
	}
	if f.DepartmentID > 0 {
		terms = append(terms, "a.did=?")
		args = append(args, f.DepartmentID)
	}
	if f.Status != nil {
		terms = append(terms, "a.status=?")
		args = append(args, *f.Status)
	}
	if len(terms) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(terms, " AND "), args
}
func unix(v int64) time.Time {
	if v <= 0 {
		return time.Time{}
	}
	return time.Unix(v, 0)
}

var _ Store = MySQLStore{}
