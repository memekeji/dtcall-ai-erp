package personalcontact

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, userID int64, search string) ([]Contact, int, error) {
	where, args := " WHERE user_id=?", []any{userID}
	if search != "" {
		where += " AND (name LIKE ? OR company LIKE ? OR position LIKE ? OR phone LIKE ? OR mobile LIKE ? OR email LIKE ?)"
		value := "%" + search + "%"
		args = append(args, value, value, value, value, value, value)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM personal_contact"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, contactSelect+where+" ORDER BY is_important DESC,name", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Contact{}
	for rows.Next() {
		var item Contact
		if err := rows.Scan(&item.ID, &item.Name, &item.Company, &item.Position, &item.Phone, &item.Mobile, &item.Email, &item.Address, &item.Notes, &item.Tags, &item.Important, &item.CreatedAt, &item.UpdatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Contact, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO personal_contact (name,company,position,phone,mobile,email,address,notes,tags,is_important,user_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Company, input.Position, input.Phone, input.Mobile, input.Email, input.Address, input.Notes, input.Tags, input.Important, userID)
	if err != nil {
		return Contact{}, err
	}
	id, err := result.LastInsertId()
	return Contact{ID: id, Name: input.Name}, err
}
func (s MySQLStore) Update(ctx context.Context, userID, id int64, input Input) error {
	return affected(s.db.ExecContext(ctx, "UPDATE personal_contact SET name=?,company=?,position=?,phone=?,mobile=?,email=?,address=?,notes=?,tags=?,is_important=?,updated_at=NOW(6) WHERE id=? AND user_id=?", input.Name, input.Company, input.Position, input.Phone, input.Mobile, input.Email, input.Address, input.Notes, input.Tags, input.Important, id, userID))
}
func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	return affected(s.db.ExecContext(ctx, "DELETE FROM personal_contact WHERE id=? AND user_id=?", id, userID))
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

const contactSelect = "SELECT id,name,company,position,phone,mobile,email,address,notes,tags,is_important,created_at,updated_at FROM personal_contact"

var _ Store = MySQLStore{}
