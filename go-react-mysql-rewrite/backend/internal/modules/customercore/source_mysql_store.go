package customercore

import (
	"context"
	"database/sql"
	"errors"
)

var ErrSourceNotFound = errors.New("customer source not found")

type SourceMySQLStore struct{ db *sql.DB }

func NewSourceMySQLStore(db *sql.DB) SourceMySQLStore { return SourceMySQLStore{db: db} }

func (s SourceMySQLStore) List(ctx context.Context, search string) ([]Source, int, error) {
	where, args := " WHERE delete_time=0", []any{}
	if search != "" {
		where += " AND title LIKE ?"
		args = append(args, "%"+search+"%")
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer_source"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,title,sort,status,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_source"+where+" ORDER BY sort,id", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Source{}
	for rows.Next() {
		var item Source
		if err := rows.Scan(&item.ID, &item.Title, &item.Sort, &item.Status, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s SourceMySQLStore) Create(ctx context.Context, input SourceInput) (Source, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO mimu_customer_source (title,sort,status,create_time,update_time,delete_time) VALUES (?,?,?,NOW(6),NOW(6),0)", input.Title, input.Sort, input.Status)
	if err != nil {
		return Source{}, err
	}
	id, err := result.LastInsertId()
	return Source{ID: id, Title: input.Title, Sort: input.Sort, Status: input.Status}, err
}

func (s SourceMySQLStore) Update(ctx context.Context, id int64, input SourceInput) error {
	return sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_source SET title=?,sort=?,status=?,update_time=NOW(6) WHERE id=? AND delete_time=0", input.Title, input.Sort, input.Status, id))
}

func (s SourceMySQLStore) Toggle(ctx context.Context, id int64) (Source, error) {
	if err := sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_source SET status=1-status,update_time=NOW(6) WHERE id=? AND delete_time=0", id)); err != nil {
		return Source{}, err
	}
	item := Source{ID: id}
	err := s.db.QueryRowContext(ctx, "SELECT title,sort,status,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_source WHERE id=?", id).Scan(&item.Title, &item.Sort, &item.Status, &item.CreateTime)
	return item, err
}

func (s SourceMySQLStore) Delete(ctx context.Context, id int64) error {
	return sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_source SET delete_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE id=? AND delete_time=0", id))
}

func sourceAffected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if count == 0 {
		return ErrSourceNotFound
	}
	return nil
}

var _ SourceStore = SourceMySQLStore{}
