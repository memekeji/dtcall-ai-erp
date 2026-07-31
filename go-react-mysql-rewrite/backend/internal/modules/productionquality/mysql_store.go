package productionquality

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, filter ListFilter) ([]QualityCheck, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT q.id,q.task_id,t.name,q.check_time,COALESCE(q.created_by_id,0),q.check_quantity,q.qualified_quantity,q.defective_quantity,q.result,q.defect_description,q.improvement_suggestion
		FROM production_quality_check q JOIN production_task t ON t.id=q.task_id
		WHERE (?=0 OR q.task_id=?) AND (?=0 OR q.result=?) ORDER BY q.check_time DESC,q.id DESC`, filter.TaskID, filter.TaskID, filter.Result, filter.Result)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []QualityCheck{}
	for rows.Next() {
		var item QualityCheck
		if err := rows.Scan(&item.ID, &item.TaskID, &item.TaskName, &item.CheckTime, &item.CreatedByID, &item.CheckQuantity, &item.QualifiedQuantity, &item.DefectiveQuantity, &item.Result, &item.DefectDescription, &item.ImprovementSuggestion); err != nil {
			return nil, err
		}
		item.QualifiedRate = rate(item.QualifiedQuantity, item.CheckQuantity)
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) Summary(ctx context.Context, filter ListFilter) (Summary, error) {
	var summary Summary
	err := s.db.QueryRowContext(ctx, `SELECT COUNT(*),COALESCE(SUM(check_quantity),0),COALESCE(SUM(qualified_quantity),0),COALESCE(SUM(result=3),0),COALESCE(SUM(result=2),0)
		FROM production_quality_check WHERE (?=0 OR task_id=?) AND (?=0 OR result=?)`, filter.TaskID, filter.TaskID, filter.Result, filter.Result).
		Scan(&summary.Total, &summary.TotalChecked, &summary.TotalQualified, &summary.PendingCount, &summary.UnqualifiedCount)
	if err != nil {
		return Summary{}, err
	}
	summary.QualifiedRate = rate(summary.TotalQualified, summary.TotalChecked)
	return summary, nil
}

func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	result, err := tx.ExecContext(ctx, `INSERT INTO production_quality_check(task_id,check_time,created_by_id,check_quantity,qualified_quantity,defective_quantity,result,defect_description,improvement_suggestion,create_time,update_time)
		VALUES(?,COALESCE(?,NOW(6)),?,?,?,?,?,?,?,NOW(6),NOW(6))`, input.TaskID, optionalTime(input), optionalID(input.CreatedByID), input.CheckQuantity, input.QualifiedQuantity, input.DefectiveQuantity, input.Result, input.DefectDescription, input.ImprovementSuggestion)
	if err != nil {
		return 0, err
	}
	if _, err = tx.ExecContext(ctx, `UPDATE production_task SET completed_quantity=?,qualified_quantity=?,defective_quantity=?,update_time=NOW(6) WHERE id=?`, input.CheckQuantity, input.QualifiedQuantity, input.DefectiveQuantity, input.TaskID); err != nil {
		return 0, err
	}
	if err = tx.Commit(); err != nil {
		return 0, err
	}
	return result.LastInsertId()
}

func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	result, err := tx.ExecContext(ctx, `UPDATE production_quality_check SET task_id=?,check_time=COALESCE(?,check_time),created_by_id=?,check_quantity=?,qualified_quantity=?,defective_quantity=?,result=?,defect_description=?,improvement_suggestion=?,update_time=NOW(6) WHERE id=?`, input.TaskID, optionalTime(input), optionalID(input.CreatedByID), input.CheckQuantity, input.QualifiedQuantity, input.DefectiveQuantity, input.Result, input.DefectDescription, input.ImprovementSuggestion, id)
	if err = changed(result, err); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, `UPDATE production_task SET completed_quantity=?,qualified_quantity=?,defective_quantity=?,update_time=NOW(6) WHERE id=?`, input.CheckQuantity, input.QualifiedQuantity, input.DefectiveQuantity, input.TaskID); err != nil {
		return err
	}
	return tx.Commit()
}

func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_quality_check WHERE id=?", id)
	return changed(result, err)
}

func optionalID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func optionalTime(input Input) any {
	if input.CheckTime.IsZero() {
		return nil
	}
	return input.CheckTime
}
func rate(numerator, denominator float64) float64 {
	if denominator == 0 {
		return 0
	}
	return numerator * 100 / denominator
}
func changed(result sql.Result, err error) error {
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
