package customercore

import (
	"context"
	"database/sql"
)

type IntentMySQLStore struct{ db *sql.DB }

func NewIntentMySQLStore(db *sql.DB) IntentMySQLStore { return IntentMySQLStore{db: db} }
func (s IntentMySQLStore) List(ctx context.Context, search string) ([]Intent, int, error) {
	where, args := " WHERE delete_time=0", []any{}
	if search != "" {
		where += " AND name LIKE ?"
		args = append(args, "%"+search+"%")
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer_intent"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,sort,status,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_intent"+where+" ORDER BY sort,id", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Intent{}
	for rows.Next() {
		var item Intent
		if err := rows.Scan(&item.ID, &item.Name, &item.Sort, &item.Status, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s IntentMySQLStore) Create(ctx context.Context, input IntentInput) (Intent, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO mimu_customer_intent (name,sort,status,create_time,update_time,delete_time) VALUES (?,?,?,NOW(6),NOW(6),0)", input.Name, input.Sort, input.Status)
	if err != nil {
		return Intent{}, err
	}
	id, err := result.LastInsertId()
	return Intent{ID: id, Name: input.Name, Sort: input.Sort, Status: input.Status}, err
}
func (s IntentMySQLStore) Update(ctx context.Context, id int64, input IntentInput) error {
	return sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_intent SET name=?,sort=?,status=?,update_time=NOW(6) WHERE id=? AND delete_time=0", input.Name, input.Sort, input.Status, id))
}
func (s IntentMySQLStore) Toggle(ctx context.Context, id int64) (Intent, error) {
	if err := sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_intent SET status=1-status,update_time=NOW(6) WHERE id=? AND delete_time=0", id)); err != nil {
		return Intent{}, err
	}
	item := Intent{ID: id}
	err := s.db.QueryRowContext(ctx, "SELECT name,sort,status,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_intent WHERE id=?", id).Scan(&item.Name, &item.Sort, &item.Status, &item.CreateTime)
	return item, err
}
func (s IntentMySQLStore) Delete(ctx context.Context, id int64) error {
	return sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_intent SET delete_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE id=? AND delete_time=0", id))
}
func (s IntentMySQLStore) UpdateSort(ctx context.Context, update SortUpdate) error {
	return sourceAffected(s.db.ExecContext(ctx, "UPDATE mimu_customer_intent SET sort=?,update_time=NOW(6) WHERE id=? AND delete_time=0", update.Sort, update.ID))
}
func (s IntentMySQLStore) BatchUpdateSort(ctx context.Context, updates []SortUpdate) error {
	transaction, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	for _, update := range updates {
		result, err := transaction.ExecContext(ctx, "UPDATE mimu_customer_intent SET sort=?,update_time=NOW(6) WHERE id=? AND delete_time=0", update.Sort, update.ID)
		if err != nil {
			_ = transaction.Rollback()
			return err
		}
		count, err := result.RowsAffected()
		if err != nil || count == 0 {
			_ = transaction.Rollback()
			return ErrSourceNotFound
		}
	}
	return transaction.Commit()
}

var _ IntentStore = IntentMySQLStore{}
