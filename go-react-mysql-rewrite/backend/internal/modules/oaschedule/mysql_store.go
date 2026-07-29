package oaschedule

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Schedule, int, error) {
	where, args := " WHERE s.delete_time=0 AND s.admin_id=?", []any{userID}
	if filter.Search != "" {
		where += " AND (s.title LIKE ? OR s.content LIKE ?)"
		term := "%" + filter.Search + "%"
		args = append(args, term, term)
	}
	if filter.LaborType > 0 {
		where += " AND s.labor_type=?"
		args = append(args, filter.LaborType)
	}
	if filter.DateFrom != "" {
		where += " AND s.start_time>=?"
		args = append(args, filter.DateFrom)
	}
	if filter.DateTo != "" {
		where += " AND s.start_time<DATE_ADD(?, INTERVAL 1 DAY)"
		args = append(args, filter.DateTo)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM oa_schedule s"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, scheduleSelect+where+" ORDER BY s.start_time DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Schedule{}
	for rows.Next() {
		item, err := scanSchedule(rows)
		if err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Detail(ctx context.Context, userID, id int64) (Schedule, error) {
	return scanSchedule(s.db.QueryRowContext(ctx, scheduleSelect+" WHERE s.id=? AND s.delete_time=0 AND s.admin_id=?", id, userID))
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Schedule, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Schedule{}, err
	}
	defer tx.Rollback()
	var conflict int
	if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM oa_schedule WHERE admin_id=? AND delete_time=0 AND start_time<=? AND end_time>=?", userID, input.EndTime, input.StartTime).Scan(&conflict); err != nil || conflict > 0 {
		if err == nil {
			err = sql.ErrNoRows
		}
		return Schedule{}, err
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO oa_schedule (title,start_time,end_time,labor_time,admin_id,did,labor_type,cid,tid,content,delete_time,create_time,update_time) VALUES (?,?,?,?,?,COALESCE((SELECT did FROM mimu_admin WHERE id=?),0),?,?,?,?,0,UNIX_TIMESTAMP(),UNIX_TIMESTAMP())", input.Title, input.StartTime, input.EndTime, input.EndTime.Sub(input.StartTime).Hours(), userID, userID, input.LaborType, nullableID(input.CategoryID), nullableID(input.TaskID), input.Content)
	if err != nil {
		return Schedule{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Schedule{}, err
	}
	if err = tx.Commit(); err != nil {
		return Schedule{}, err
	}
	return Schedule{ID: id, Title: input.Title}, nil
}
func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE oa_schedule SET delete_time=UNIX_TIMESTAMP(),update_time=UNIX_TIMESTAMP() WHERE id=? AND admin_id=? AND delete_time=0", id, userID)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

type scanner interface{ Scan(...any) error }

func scanSchedule(row scanner) (Schedule, error) {
	var item Schedule
	err := row.Scan(&item.ID, &item.Title, &item.StartTime, &item.EndTime, &item.LaborTime, &item.LaborType, &item.CategoryID, &item.TaskID, &item.Content, &item.WorkCategory, &item.Task, &item.Project)
	if item.LaborType == 1 {
		item.LaborTypeDisplay = "案头工作"
	} else {
		item.LaborTypeDisplay = "外勤工作"
	}
	return item, err
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}

const scheduleSelect = "SELECT s.id,s.title,DATE_FORMAT(s.start_time,'%Y-%m-%dT%H:%i'),DATE_FORMAT(s.end_time,'%Y-%m-%dT%H:%i'),s.labor_time,s.labor_type,COALESCE(s.cid,0),COALESCE(s.tid,0),s.content,'',COALESCE(t.title,''),'无项目' FROM oa_schedule s LEFT JOIN task t ON t.id=s.tid"

var _ Store = MySQLStore{}
