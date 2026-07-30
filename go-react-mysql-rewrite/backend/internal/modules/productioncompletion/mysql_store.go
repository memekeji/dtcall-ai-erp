package productioncompletion

import (
	"context"
	"database/sql"
	"fmt"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context) ([]Report, error) {
	r, e := s.db.QueryContext(c, "SELECT id,code,production_task_id,DATE_FORMAT(report_date,'%Y-%m-%d'),reported_quantity,qualified_quantity,defective_quantity,work_hours,remarks,status FROM production_work_completion_report ORDER BY id DESC")
	if e != nil {
		return nil, e
	}
	defer r.Close()
	v := []Report{}
	for r.Next() {
		var x Report
		if e = r.Scan(&x.ID, &x.Code, &x.ProductionTaskID, &x.ReportDate, &x.ReportedQuantity, &x.QualifiedQuantity, &x.DefectiveQuantity, &x.WorkHours, &x.Remarks, &x.Status); e != nil {
			return nil, e
		}
		v = append(v, x)
	}
	return v, r.Err()
}
func (s MySQLStore) Create(c context.Context, v Input) (int64, error) {
	code := fmt.Sprintf("WC-%d", v.ProductionTaskID)
	r, e := s.db.ExecContext(c, "INSERT INTO production_work_completion_report(code,production_task_id,report_date,reported_quantity,qualified_quantity,defective_quantity,work_hours,remarks,status,create_time)VALUES(?,?,?,?,?,?,?,?,1,NOW(6))", code, v.ProductionTaskID, v.ReportDate, v.ReportedQuantity, v.QualifiedQuantity, v.DefectiveQuantity, v.WorkHours, v.Remarks)
	if e != nil {
		return 0, e
	}
	return r.LastInsertId()
}
func (s MySQLStore) Approve(c context.Context, id int64) error {
	tx, e := s.db.BeginTx(c, nil)
	if e != nil {
		return e
	}
	var task int64
	var q, d float64
	e = tx.QueryRowContext(c, "SELECT production_task_id,qualified_quantity,defective_quantity FROM production_work_completion_report WHERE id=? AND status=1 FOR UPDATE", id).Scan(&task, &q, &d)
	if e == nil {
		_, e = tx.ExecContext(c, "UPDATE production_work_completion_report SET status=2,approved_time=NOW(6) WHERE id=?", id)
	}
	if e == nil {
		_, e = tx.ExecContext(c, "UPDATE production_task SET completed_quantity=completed_quantity+?,qualified_quantity=qualified_quantity+?,defective_quantity=defective_quantity+?,update_time=NOW(6) WHERE id=?", q+d, q, d, task)
	}
	if e != nil {
		tx.Rollback()
		return e
	}
	return tx.Commit()
}
func (s MySQLStore) ListRedFlush(c context.Context) ([]RedFlush, error) {
	r, e := s.db.QueryContext(c, "SELECT id,code,completion_report_id,DATE_FORMAT(red_flush_date,'%Y-%m-%d'),red_flush_reason,red_flush_quantity,status FROM production_work_completion_red_flush ORDER BY id DESC")
	if e != nil {
		return nil, e
	}
	defer r.Close()
	v := []RedFlush{}
	for r.Next() {
		var x RedFlush
		if e = r.Scan(&x.ID, &x.Code, &x.CompletionReportID, &x.RedFlushDate, &x.RedFlushReason, &x.RedFlushQuantity, &x.Status); e != nil {
			return nil, e
		}
		v = append(v, x)
	}
	return v, r.Err()
}
func (s MySQLStore) CreateRedFlush(c context.Context, v RedFlushInput) (int64, error) {
	code := fmt.Sprintf("WR-%d-%d", v.CompletionReportID, time.Now().UnixNano())
	r, e := s.db.ExecContext(c, "INSERT INTO production_work_completion_red_flush(code,completion_report_id,red_flush_date,red_flush_reason,red_flush_quantity,status,create_time) VALUES(?,?,?,?,?,1,NOW(6))", code, v.CompletionReportID, v.RedFlushDate, v.RedFlushReason, v.RedFlushQuantity)
	if e != nil {
		return 0, e
	}
	return r.LastInsertId()
}
func (s MySQLStore) ApproveRedFlush(c context.Context, id int64) error {
	r, e := s.db.ExecContext(c, "UPDATE production_work_completion_red_flush SET status=2,approved_time=NOW(6) WHERE id=? AND status=1", id)
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil {
		return e
	}
	if n != 1 {
		return fmt.Errorf("red flush transition rejected")
	}
	return nil
}
func (s MySQLStore) ExecuteRedFlush(c context.Context, id int64) error {
	tx, e := s.db.BeginTx(c, nil)
	if e != nil {
		return e
	}
	var reportID, taskID int64
	var quantity, reported, qualified, defective float64
	e = tx.QueryRowContext(c, "SELECT f.completion_report_id,r.production_task_id,f.red_flush_quantity,r.reported_quantity,r.qualified_quantity,r.defective_quantity FROM production_work_completion_red_flush f JOIN production_work_completion_report r ON r.id=f.completion_report_id WHERE f.id=? AND f.status=2 AND r.status=2 FOR UPDATE", id).Scan(&reportID, &taskID, &quantity, &reported, &qualified, &defective)
	if e == nil && quantity > reported {
		e = fmt.Errorf("red flush quantity exceeds report")
	}
	if e == nil {
		_, e = tx.ExecContext(c, "UPDATE production_task SET completed_quantity=GREATEST(0,completed_quantity-?),qualified_quantity=GREATEST(0,qualified_quantity-?),defective_quantity=GREATEST(0,defective_quantity-?),update_time=NOW(6) WHERE id=?", quantity, quantity*qualified/reported, quantity*defective/reported, taskID)
	}
	if e == nil {
		_, e = tx.ExecContext(c, "UPDATE production_work_completion_red_flush SET status=3,executed_time=NOW(6) WHERE id=?", id)
	}
	if e == nil && quantity == reported {
		_, e = tx.ExecContext(c, "UPDATE production_work_completion_report SET status=3 WHERE id=?", reportID)
	}
	if e != nil {
		_ = tx.Rollback()
		return e
	}
	return tx.Commit()
}

var _ Store = MySQLStore{}
