package personalnote

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, userID int64, filter ListFilter) ([]Note, int, error) {
	where := " WHERE user_id=?"
	args := []any{userID}
	if filter.Search != "" {
		where += " AND (title LIKE ? OR content LIKE ? OR tags LIKE ?)"
		query := "%" + filter.Search + "%"
		args = append(args, query, query, query)
	}
	if filter.Category != "" {
		where += " AND category=?"
		args = append(args, filter.Category)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM personal_note"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, noteSelect+where+" ORDER BY is_important DESC, updated_at DESC LIMIT ? OFFSET ?", queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Note{}
	for rows.Next() {
		var item Note
		if err := rows.Scan(&item.ID, &item.Title, &item.Content, &item.Category, &item.Tags, &item.Important, &item.Private, &item.CreatedAt, &item.UpdatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input NoteInput) (Note, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO personal_note (title,content,category,tags,is_important,is_private,user_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Title, input.Content, input.Category, input.Tags, input.Important, input.Private, userID)
	if err != nil {
		return Note{}, err
	}
	id, err := result.LastInsertId()
	return Note{ID: id, Title: input.Title}, err
}
func (s MySQLStore) Update(ctx context.Context, userID, id int64, input NoteInput) error {
	return affected(s.db.ExecContext(ctx, "UPDATE personal_note SET title=?,content=?,category=?,tags=?,is_important=?,is_private=?,updated_at=NOW(6) WHERE id=? AND user_id=?", input.Title, input.Content, input.Category, input.Tags, input.Important, input.Private, id, userID))
}
func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	return affected(s.db.ExecContext(ctx, "DELETE FROM personal_note WHERE id=? AND user_id=?", id, userID))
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
		return ErrNotFound
	}
	return nil
}

const noteSelect = "SELECT id,title,content,category,tags,is_important,is_private,created_at,updated_at FROM personal_note"

var _ Store = MySQLStore{}
