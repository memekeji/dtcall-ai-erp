package spidercore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context) ([]Task, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT id,name,target_description,target_count,status,priority,COALESCE(created_by_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM spider_acquisition_task ORDER BY updated_at DESC,id DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Task{}
	for rows.Next() {
		var item Task
		if err := rows.Scan(&item.ID, &item.Name, &item.TargetDescription, &item.TargetCount, &item.Status, &item.Priority, &item.CreatedByID, &item.CreatedAt, &item.UpdatedAt); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Task, error) {
	var item Task
	err := s.db.QueryRowContext(ctx, `SELECT id,name,target_description,target_count,status,priority,COALESCE(created_by_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM spider_acquisition_task WHERE id=?`, id).Scan(&item.ID, &item.Name, &item.TargetDescription, &item.TargetCount, &item.Status, &item.Priority, &item.CreatedByID, &item.CreatedAt, &item.UpdatedAt)
	return item, err
}
func (s MySQLStore) Create(ctx context.Context, input TaskInput, actor int64) (Task, error) {
	if err := ValidTaskInput(input); err != nil {
		return Task{}, err
	}
	if input.Priority == 0 {
		input.Priority = 100
	}
	targetSpec, _ := json.Marshal(input.TargetSpec)
	sourceConfig, _ := json.Marshal(input.SourceConfig)
	result, err := s.db.ExecContext(ctx, `INSERT INTO spider_acquisition_task(name,target_description,target_count,target_spec,source_config,created_by_id,status,priority) VALUES(?,?,?,?,?,?,?,?)`, input.Name, input.TargetDescription, input.TargetCount, targetSpec, sourceConfig, nullID(actor), StatusDraft, input.Priority)
	if err != nil {
		return Task{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Task{}, err
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) Action(ctx context.Context, id int64, action string, actor int64) (Task, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Task{}, err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, `SELECT status FROM spider_acquisition_task WHERE id=? FOR UPDATE`, id).Scan(&status); err != nil {
		return Task{}, err
	}
	next, err := actionTarget(status, action)
	if err != nil {
		return Task{}, err
	}
	var result sql.Result
	if action == "retry" {
		result, err = tx.ExecContext(ctx, `UPDATE spider_acquisition_task SET status=?,next_run_at=NOW(6),updated_at=NOW(6) WHERE id=?`, next, id)
	} else {
		result, err = tx.ExecContext(ctx, `UPDATE spider_acquisition_task SET status=?,updated_at=NOW(6) WHERE id=?`, next, id)
	}
	if err != nil {
		return Task{}, err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected != 1 {
		return Task{}, errors.New("采集任务状态更新失败")
	}
	if next == StatusQueued {
		if _, err = tx.ExecContext(ctx, `INSERT INTO spider_acquisition_run(task_id,status,attempt,created_by_id) VALUES(?,?,?,?)`, id, runStatus(next), 1, nullID(actor)); err != nil {
			return Task{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return Task{}, err
	}
	return s.Get(ctx, id)
}
func nullID(id int64) any {
	if id > 0 {
		return id
	}
	return nil
}
func runStatus(status string) string {
	if status == StatusQueued {
		return "pending"
	}
	return status
}

var _ Store = MySQLStore{}
