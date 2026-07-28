package workrecord

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Record, int, error) {
	where, args := " WHERE user_id=?", []any{userID}
	if filter.Search != "" {
		where += " AND (title LIKE ? OR content LIKE ?)"
		value := "%" + filter.Search + "%"
		args = append(args, value, value)
	}
	if filter.WorkType != "" {
		where += " AND work_type=?"
		args = append(args, filter.WorkType)
	}
	if filter.DateFrom != "" {
		where += " AND work_date>=?"
		args = append(args, filter.DateFrom)
	}
	if filter.DateTo != "" {
		where += " AND work_date<=?"
		args = append(args, filter.DateTo)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM personal_work_record"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, recordSelect+where+" ORDER BY work_date DESC,start_time DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Record{}
	for rows.Next() {
		var item Record
		if err := rows.Scan(&item.ID, &item.Title, &item.Content, &item.WorkType, &item.WorkDate, &item.StartTime, &item.EndTime, &item.Duration, &item.Progress, &item.Difficulty, &item.Result, &item.Problem, &item.NextPlan); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Record, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO personal_work_record (title,content,work_type,work_date,start_time,end_time,duration,progress,difficulty,result,problem,next_plan,user_id,department_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,NULLIF((SELECT did FROM mimu_admin WHERE id=?),0),NOW(6),NOW(6))", input.Title, input.Content, input.WorkType, input.WorkDate, input.StartTime, input.EndTime, input.Duration, input.Progress, input.Difficulty, input.Result, input.Problem, input.NextPlan, userID, userID)
	if err != nil {
		return Record{}, err
	}
	id, err := result.LastInsertId()
	return Record{ID: id, Title: input.Title}, err
}
func (s MySQLStore) Update(ctx context.Context, userID, id int64, input Input) error {
	return affected(s.db.ExecContext(ctx, "UPDATE personal_work_record SET title=?,content=?,work_type=?,work_date=?,start_time=?,end_time=?,duration=?,progress=?,difficulty=?,result=?,problem=?,next_plan=?,updated_at=NOW(6) WHERE id=? AND user_id=?", input.Title, input.Content, input.WorkType, input.WorkDate, input.StartTime, input.EndTime, input.Duration, input.Progress, input.Difficulty, input.Result, input.Problem, input.NextPlan, id, userID))
}
func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	return affected(s.db.ExecContext(ctx, "DELETE FROM personal_work_record WHERE id=? AND user_id=?", id, userID))
}
func affected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

const recordSelect = "SELECT id,title,content,work_type,DATE_FORMAT(work_date,'%Y-%m-%d'),TIME_FORMAT(start_time,'%H:%i'),TIME_FORMAT(end_time,'%H:%i'),duration,progress,difficulty,result,problem,next_plan FROM personal_work_record"

var _ Store = MySQLStore{}
