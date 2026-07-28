package personaltask

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context, u int64, f Filter) ([]Task, int, error) {
	q := " WHERE user_id=?"
	a := []any{u}
	if f.Status != "" {
		q += " AND status=?"
		a = append(a, f.Status)
	}
	if f.Priority > 0 {
		q += " AND priority=?"
		a = append(a, f.Priority)
	}
	var n int
	if e := s.db.QueryRowContext(c, "SELECT COUNT(*) FROM personal_task"+q, a...).Scan(&n); e != nil {
		return nil, 0, e
	}
	r, e := s.db.QueryContext(c, "SELECT id,title,description,priority,status,progress,DATE_FORMAT(due_date,'%Y-%m-%dT%H:%i'),estimated_hours,actual_hours FROM personal_task"+q+" ORDER BY priority DESC,due_date", a...)
	if e != nil {
		return nil, 0, e
	}
	defer r.Close()
	v := []Task{}
	for r.Next() {
		var x Task
		if e = r.Scan(&x.ID, &x.Title, &x.Description, &x.Priority, &x.Status, &x.Progress, &x.DueDate, &x.EstimatedHours, &x.ActualHours); e != nil {
			return nil, 0, e
		}
		v = append(v, x)
	}
	return v, n, r.Err()
}
func (s MySQLStore) Create(c context.Context, u int64, i Input) (Task, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO personal_task (title,description,priority,status,due_date,progress,estimated_hours,actual_hours,user_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", i.Title, i.Description, i.Priority, i.Status, nullableString(i.DueDate), i.Progress, i.EstimatedHours, i.ActualHours, u)
	if e != nil {
		return Task{}, e
	}
	id, e := r.LastInsertId()
	return Task{ID: id, Title: i.Title}, e
}
func (s MySQLStore) Update(c context.Context, u, id int64, i Input) error {
	_, e := s.db.ExecContext(c, "UPDATE personal_task SET title=?,description=?,priority=?,status=?,due_date=?,progress=?,estimated_hours=?,actual_hours=?,updated_at=NOW(6) WHERE id=? AND user_id=?", i.Title, i.Description, i.Priority, i.Status, nullableString(i.DueDate), i.Progress, i.EstimatedHours, i.ActualHours, id, u)
	return e
}
func (s MySQLStore) Delete(c context.Context, u, id int64) error {
	_, e := s.db.ExecContext(c, "DELETE FROM personal_task WHERE id=? AND user_id=?", id, u)
	return e
}
func (s MySQLStore) Toggle(c context.Context, u, id int64) (Task, error) {
	_, e := s.db.ExecContext(c, "UPDATE personal_task SET completed_at=IF(status='completed',NULL,NOW(6)),progress=IF(status='completed',0,100),status=IF(status='completed','todo','completed'),updated_at=NOW(6) WHERE id=? AND user_id=?", id, u)
	if e != nil {
		return Task{}, e
	}
	return Task{ID: id, Status: "completed", Progress: 100}, nil
}
func nullableString(value string) any {
	if value == "" {
		return nil
	}
	return value
}
