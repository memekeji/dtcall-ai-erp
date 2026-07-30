package productionplan

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

var ErrInvalidStatus = errors.New("invalid production plan status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Plan, error) {
	q := "SELECT id,name,code,quantity,unit,DATE_FORMAT(plan_start_date,'%Y-%m-%d'),DATE_FORMAT(plan_end_date,'%Y-%m-%d'),status,priority,description FROM production_plan"
	args := []any{}
	if f.Status > 0 {
		q += " WHERE status=?"
		args = append(args, f.Status)
	}
	rows, e := s.db.QueryContext(ctx, q+" ORDER BY create_time DESC", args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Plan{}
	for rows.Next() {
		var x Plan
		if e = rows.Scan(&x.ID, &x.Name, &x.Code, &x.Quantity, &x.Unit, &x.PlanStartDate, &x.PlanEndDate, &x.Status, &x.Priority, &x.Description); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, v Input) (int64, error) {
	code := v.Code
	if code == "" {
		code = "PP" + time.Now().Format("20060102150405.000")
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO production_plan(name,code,product_id,bom_id,quantity,unit,plan_start_date,plan_end_date,status,priority,manager_id,description)VALUES(?,?,?,?,?,?,?,?,1,?,?,?)", v.Name, code, nilID(v.ProductID), nilID(v.BOMID), v.Quantity, v.Unit, v.PlanStartDate, v.PlanEndDate, v.Priority, nilID(v.ManagerID), v.Description)
	if e != nil {
		return 0, e
	}
	id, _ := r.LastInsertId()
	return id, nil
}
func (s MySQLStore) Transition(ctx context.Context, id int64, a string) error {
	target, allowed := map[string]struct{ to, from int }{"review": {2, 1}, "start": {3, 2}, "complete": {4, 3}, "cancel": {5, 1}, "suspend": {6, 3}, "resume": {3, 6}}[a]
	if !allowed {
		return ErrInvalidStatus
	}
	q := "UPDATE production_plan SET status=?"
	args := []any{target.to}
	if a == "start" {
		q += ",actual_start_date=CURDATE()"
	}
	if a == "complete" {
		q += ",actual_end_date=CURDATE()"
	}
	q += " WHERE id=? AND status=?"
	args = append(args, id, target.from)
	r, e := s.db.ExecContext(ctx, q, args...)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
