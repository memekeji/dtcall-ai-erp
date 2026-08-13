package systemtask

import (
	"context"
	"database/sql"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, query Query) (Page, error) {
	where, args := " WHERE 1=1", []any{}
	if query.Search != "" {
		where += " AND name LIKE ?"
		args = append(args, "%"+query.Search+"%")
	}
	if query.Status != "" {
		where += " AND status=?"
		args = append(args, query.Status)
	}
	var total int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM system_task"+where, args...).Scan(&total); err != nil {
		return Page{}, err
	}
	offset := (query.Page - 1) * query.PageSize
	rows, err := s.db.QueryContext(ctx, taskSelect+where+" ORDER BY created_at DESC LIMIT ? OFFSET ?", append(args, query.PageSize, offset)...)
	if err != nil {
		return Page{}, err
	}
	defer rows.Close()
	items := []Task{}
	for rows.Next() {
		var item Task
		if err = scanTask(rows, &item); err != nil {
			return Page{}, err
		}
		items = append(items, item)
	}
	return Page{Items: items, Total: total, Page: query.Page, PageSize: query.PageSize}, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Task, error) {
	var task Task
	err := scanTask(s.db.QueryRowContext(ctx, taskSelect+" WHERE id=?", id), &task)
	return task, err
}
func (s MySQLStore) Save(ctx context.Context, task Task) (Task, error) {
	if task.ID > 0 {
		result, err := s.db.ExecContext(ctx, "UPDATE system_task SET name=?,command=?,cron_expression=?,description=?,status=?,updated_at=NOW() WHERE id=?", task.Name, task.Command, task.CronExpression, task.Description, task.Status, task.ID)
		if err != nil {
			return task, err
		}
		if count, _ := result.RowsAffected(); count == 0 {
			return task, sql.ErrNoRows
		}
		return s.Get(ctx, task.ID)
	}
	result, err := s.db.ExecContext(ctx, "INSERT INTO system_task (name,command,cron_expression,description,status,run_count,error_count,last_error,created_at,updated_at) VALUES (?,?,?,?,?,?,?, ?,NOW(),NOW())", task.Name, task.Command, task.CronExpression, task.Description, task.Status, 0, 0, "")
	if err != nil {
		return task, err
	}
	task.ID, _ = result.LastInsertId()
	return s.Get(ctx, task.ID)
}
func (s MySQLStore) Toggle(ctx context.Context, id int64) (Task, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_task SET status=IF(status='active','inactive','active'),updated_at=NOW() WHERE id=?", id)
	if err != nil {
		return Task{}, err
	}
	if count, _ := result.RowsAffected(); count == 0 {
		return Task{}, sql.ErrNoRows
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) Trigger(ctx context.Context, id int64, now time.Time) (Run, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_task SET last_run_time=?,run_count=run_count+1,updated_at=NOW() WHERE id=?", now, id)
	if err != nil {
		return Run{}, err
	}
	if count, _ := result.RowsAffected(); count == 0 {
		return Run{}, sql.ErrNoRows
	}
	result, err = s.db.ExecContext(ctx, "INSERT INTO system_task_run (task_id,status,trigger_type,message,started_at,created_at) VALUES (?, 'queued', 'manual', '等待受管执行器处理', ?, NOW())", id, now)
	if err != nil {
		return Run{}, err
	}
	run := Run{ID: 0, TaskID: id, Status: "queued", TriggerType: "manual", Message: "等待受管执行器处理", StartedAt: now}
	run.ID, _ = result.LastInsertId()
	return run, nil
}
func (s MySQLStore) ListRuns(ctx context.Context, id int64) ([]Run, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,task_id,status,trigger_type,message,started_at,finished_at FROM system_task_run WHERE task_id=? ORDER BY started_at DESC,id DESC", id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Run{}
	for rows.Next() {
		var item Run
		var finished sql.NullTime
		if err = rows.Scan(&item.ID, &item.TaskID, &item.Status, &item.TriggerType, &item.Message, &item.StartedAt, &finished); err != nil {
			return nil, err
		}
		if finished.Valid {
			item.FinishedAt = &finished.Time
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

const taskSelect = "SELECT id,name,command,cron_expression,description,status,last_run_time,next_run_time,run_count,error_count,last_error,creator_id,created_at,updated_at FROM system_task"

type scanner interface{ Scan(...any) error }

func scanTask(row scanner, task *Task) error {
	var lastRun, nextRun sql.NullTime
	var creator sql.NullInt64
	if err := row.Scan(&task.ID, &task.Name, &task.Command, &task.CronExpression, &task.Description, &task.Status, &lastRun, &nextRun, &task.RunCount, &task.ErrorCount, &task.LastError, &creator, &task.CreatedAt, &task.UpdatedAt); err != nil {
		return err
	}
	if lastRun.Valid {
		task.LastRunTime = &lastRun.Time
	}
	if nextRun.Valid {
		task.NextRunTime = &nextRun.Time
	}
	if creator.Valid {
		task.CreatorID = &creator.Int64
	}
	return nil
}

var _ Store = MySQLStore{}
