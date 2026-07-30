package personaldashboard

import (
	"context"
	"database/sql"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) Load(ctx context.Context, userID int64, today time.Time) (Dashboard, error) {
	data := Dashboard{TodayRecords: []WorkRecord{}, PendingTasks: []Task{}, RecentNotes: []Note{}}
	if err := s.db.QueryRowContext(ctx, `SELECT
		COUNT(*),
		COALESCE(SUM(status='completed'), 0),
		COALESCE(SUM(status IN ('todo','in_progress')), 0)
		FROM personal_task WHERE user_id=?`, userID).Scan(&data.Stats.TotalTasks, &data.Stats.CompletedTasks, &data.Stats.PendingTasks); err != nil {
		return Dashboard{}, err
	}
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM personal_note WHERE user_id=?", userID).Scan(&data.Stats.TotalNotes); err != nil {
		return Dashboard{}, err
	}

	records, err := s.db.QueryContext(ctx, "SELECT id,title,content,TIME_FORMAT(start_time,'%H:%i') FROM personal_work_record WHERE user_id=? AND work_date=? ORDER BY start_time ASC LIMIT 5", userID, today.Format("2006-01-02"))
	if err != nil {
		return Dashboard{}, err
	}
	defer records.Close()
	for records.Next() {
		var item WorkRecord
		if err := records.Scan(&item.ID, &item.Title, &item.Content, &item.StartTime); err != nil {
			return Dashboard{}, err
		}
		data.TodayRecords = append(data.TodayRecords, item)
	}
	if err := records.Err(); err != nil {
		return Dashboard{}, err
	}

	tasks, err := s.db.QueryContext(ctx, "SELECT id,title,description,priority,status,DATE_FORMAT(due_date,'%Y-%m-%dT%H:%i') FROM personal_task WHERE user_id=? AND status IN ('todo','in_progress') ORDER BY priority DESC,due_date ASC LIMIT 5", userID)
	if err != nil {
		return Dashboard{}, err
	}
	defer tasks.Close()
	for tasks.Next() {
		var item Task
		if err := tasks.Scan(&item.ID, &item.Title, &item.Description, &item.Priority, &item.Status, &item.DueDate); err != nil {
			return Dashboard{}, err
		}
		data.PendingTasks = append(data.PendingTasks, item)
	}
	if err := tasks.Err(); err != nil {
		return Dashboard{}, err
	}

	notes, err := s.db.QueryContext(ctx, "SELECT id,title,content,category,is_important FROM personal_note WHERE user_id=? ORDER BY updated_at DESC LIMIT 5", userID)
	if err != nil {
		return Dashboard{}, err
	}
	defer notes.Close()
	for notes.Next() {
		var item Note
		if err := notes.Scan(&item.ID, &item.Title, &item.Content, &item.Category, &item.Important); err != nil {
			return Dashboard{}, err
		}
		data.RecentNotes = append(data.RecentNotes, item)
	}
	if err := notes.Err(); err != nil {
		return Dashboard{}, err
	}
	return data, nil
}

var _ Store = MySQLStore{}
