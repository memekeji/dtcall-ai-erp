package customercore

import (
	"context"
	"database/sql"
)

type GradeMySQLStore struct{ db *sql.DB }

func NewGradeMySQLStore(db *sql.DB) GradeMySQLStore { return GradeMySQLStore{db: db} }

func (s GradeMySQLStore) List(ctx context.Context, search string) ([]Grade, int, error) {
	where, args := " WHERE delete_time=0", []any{}
	if search != "" {
		where += " AND title LIKE ?"
		args = append(args, "%"+search+"%")
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer_grade"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,title,sort,status,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_grade"+where+" ORDER BY sort,id", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Grade{}
	for rows.Next() {
		var item Grade
		if err := rows.Scan(&item.ID, &item.Title, &item.Sort, &item.Status, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s GradeMySQLStore) Create(ctx context.Context, input GradeInput) (Grade, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO mimu_customer_grade (title,sort,status,create_time,update_time,delete_time) VALUES (?,?,?,NOW(6),NOW(6),0)", input.Title, input.Sort, input.Status)
	if err != nil {
		return Grade{}, err
	}
	id, err := result.LastInsertId()
	return Grade{ID: id, Title: input.Title, Sort: input.Sort, Status: input.Status}, err
}

func (s GradeMySQLStore) Update(ctx context.Context, id int64, input GradeInput) error {
	return sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_grade SET title=?,sort=?,status=?,update_time=NOW(6) WHERE id=? AND delete_time=0", input.Title, input.Sort, input.Status, id))
}

func (s GradeMySQLStore) Toggle(ctx context.Context, id int64) (Grade, error) {
	if err := sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_grade SET status=1-status,update_time=NOW(6) WHERE id=? AND delete_time=0", id)); err != nil {
		return Grade{}, err
	}
	item := Grade{ID: id}
	err := s.db.QueryRowContext(ctx, "SELECT title,sort,status,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_grade WHERE id=?", id).Scan(&item.Title, &item.Sort, &item.Status, &item.CreateTime)
	return item, err
}

func (s GradeMySQLStore) Delete(ctx context.Context, id int64) error {
	return sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_grade SET delete_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE id=? AND delete_time=0", id))
}

var _ GradeStore = GradeMySQLStore{}
