package financecore

import (
	"context"
	"database/sql"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context, u int64, q string) ([]Expense, int, error) {
	w, a := " WHERE admin_id=?", []any{u}
	if q != "" {
		w += " AND code LIKE ?"
		a = append(a, "%"+q+"%")
	}
	var n int
	if e := s.db.QueryRowContext(c, "SELECT COUNT(*) FROM finance_expense"+w, a...).Scan(&n); e != nil {
		return nil, 0, e
	}
	rows, e := s.db.QueryContext(c, "SELECT id,code,CAST(cost AS CHAR),income_month,expense_time,remark,check_status FROM finance_expense"+w+" ORDER BY create_time DESC", a...)
	if e != nil {
		return nil, 0, e
	}
	defer rows.Close()
	x := []Expense{}
	for rows.Next() {
		var v Expense
		if e = rows.Scan(&v.ID, &v.Code, &v.Cost, &v.IncomeMonth, &v.ExpenseTime, &v.Remark, &v.CheckStatus); e != nil {
			return nil, 0, e
		}
		x = append(x, v)
	}
	return x, n, rows.Err()
}
func (s MySQLStore) Create(c context.Context, u int64, v Input) (Expense, error) {
	code := "BX" + time.Now().Format("20060102150405")
	r, e := s.db.ExecContext(c, "INSERT INTO finance_expense(code,admin_id,cost,income_month,expense_time,remark,create_time)VALUES(?,?,?,?,?,?,UNIX_TIMESTAMP())", code, u, v.Cost, v.IncomeMonth, v.ExpenseTime, v.Remark)
	if e != nil {
		return Expense{}, e
	}
	id, e := r.LastInsertId()
	return Expense{ID: id, Code: code}, e
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	_, e := s.db.ExecContext(c, "UPDATE finance_expense SET cost=?,income_month=?,expense_time=?,remark=? WHERE id=?", v.Cost, v.IncomeMonth, v.ExpenseTime, v.Remark, id)
	return e
}
func (s MySQLStore) Delete(c context.Context, id int64) error {
	_, e := s.db.ExecContext(c, "DELETE FROM finance_expense WHERE id=?", id)
	return e
}

var _ Store = MySQLStore{}
