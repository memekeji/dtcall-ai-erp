package position

import (
	"context"
	"database/sql"
	"errors"
	"strings"
)

type MySQLStore struct {
	db *sql.DB
}

func NewMySQLStore(db *sql.DB) MySQLStore {
	return MySQLStore{db: db}
}

func (store MySQLStore) List(ctx context.Context, filter ListFilter) ([]Position, int64, error) {
	where, args := positionWhere(filter)
	var count int64
	if err := store.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_position"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), filter.PageSize, (filter.Page-1)*filter.PageSize)
	rows, err := store.db.QueryContext(ctx, "SELECT id, title, did, `desc`, sort, status, create_time, update_time FROM mimu_position"+where+" ORDER BY sort, id LIMIT ? OFFSET ?", queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Position{}
	for rows.Next() {
		item, err := scanPosition(rows)
		if err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (store MySQLStore) Get(ctx context.Context, id int64) (Position, error) {
	item, err := scanPosition(store.db.QueryRowContext(ctx, "SELECT id, title, did, `desc`, sort, status, create_time, update_time FROM mimu_position WHERE id = ? LIMIT 1", id))
	if errors.Is(err, sql.ErrNoRows) {
		return Position{}, ErrNotFound
	}
	return item, err
}

func (store MySQLStore) Create(ctx context.Context, input PositionInput) (Position, error) {
	result, err := store.db.ExecContext(ctx, "INSERT INTO mimu_position (title, did, `desc`, sort, status, create_time, update_time) VALUES (?, ?, ?, ?, ?, NOW(), NOW())", input.Title, input.DepartmentID, input.Description, input.Sort, input.Status)
	if err != nil {
		return Position{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Position{}, err
	}
	return store.Get(ctx, id)
}

func (store MySQLStore) Update(ctx context.Context, id int64, input PositionInput) error {
	return store.mutate(ctx, "UPDATE mimu_position SET title = ?, did = ?, `desc` = ?, sort = ?, status = ?, update_time = NOW() WHERE id = ?", input.Title, input.DepartmentID, input.Description, input.Sort, input.Status, id)
}

func (store MySQLStore) Delete(ctx context.Context, id int64) error {
	return store.mutate(ctx, "DELETE FROM mimu_position WHERE id = ?", id)
}

func (store MySQLStore) SetStatus(ctx context.Context, id int64, status int) error {
	return store.mutate(ctx, "UPDATE mimu_position SET status = ?, update_time = NOW() WHERE id = ?", status, id)
}

func (store MySQLStore) mutate(ctx context.Context, query string, args ...any) error {
	result, err := store.db.ExecContext(ctx, query, args...)
	if err != nil {
		return err
	}
	updated, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if updated == 0 {
		return ErrNotFound
	}
	return nil
}

type positionScanner interface {
	Scan(dest ...any) error
}

func scanPosition(scanner positionScanner) (Position, error) {
	item := Position{}
	err := scanner.Scan(&item.ID, &item.Title, &item.DepartmentID, &item.Description, &item.Sort, &item.Status, &item.CreatedAt, &item.UpdatedAt)
	return item, err
}

func positionWhere(filter ListFilter) (string, []any) {
	clauses := []string{}
	args := []any{}
	if filter.Keyword != "" {
		clauses = append(clauses, "title LIKE ?")
		args = append(args, "%"+filter.Keyword+"%")
	}
	if filter.Status != nil {
		clauses = append(clauses, "status = ?")
		args = append(args, *filter.Status)
	}
	if len(clauses) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(clauses, " AND "), args
}

var _ Store = MySQLStore{}
