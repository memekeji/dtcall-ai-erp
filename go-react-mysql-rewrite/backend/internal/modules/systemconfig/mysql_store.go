package systemconfig

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(ctx context.Context) ([]Config, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,`key`,value,COALESCE(description,''),is_active FROM system_configuration ORDER BY id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Config{}
	for rows.Next() {
		var c Config
		var active int
		if err = rows.Scan(&c.ID, &c.Key, &c.Value, &c.Description, &active); err != nil {
			return nil, err
		}
		c.Active = active == 1
		items = append(items, c)
	}
	return items, rows.Err()
}
func (s MySQLStore) Save(ctx context.Context, input Input) (Config, error) {
	if input.ID > 0 {
		_, err := s.db.ExecContext(ctx, "UPDATE system_configuration SET `key`=?,value=?,description=?,is_active=?,updated_at=NOW() WHERE id=?", input.Key, input.Value, input.Description, input.Active, input.ID)
		if err != nil {
			return Config{}, err
		}
		return s.get(ctx, input.ID)
	}
	r, err := s.db.ExecContext(ctx, "INSERT INTO system_configuration (`key`,value,description,is_active,created_at,updated_at) VALUES (?,?,?,?,NOW(),NOW()) ON DUPLICATE KEY UPDATE value=VALUES(value),description=VALUES(description),is_active=VALUES(is_active),updated_at=NOW()", input.Key, input.Value, input.Description, input.Active)
	if err != nil {
		return Config{}, err
	}
	id, err := r.LastInsertId()
	if err != nil {
		return Config{}, err
	}
	if id == 0 {
		return Config{Key: input.Key, Value: input.Value, Description: input.Description, Active: input.Active}, nil
	}
	return s.get(ctx, id)
}
func (s MySQLStore) UpdateValue(ctx context.Context, key, value string) (Config, error) {
	_, err := s.db.ExecContext(ctx, "INSERT INTO system_configuration (`key`,value,description,is_active,created_at,updated_at) VALUES (?,?,'',1,NOW(),NOW()) ON DUPLICATE KEY UPDATE value=VALUES(value),is_active=1,updated_at=NOW()", key, value)
	if err != nil {
		return Config{}, err
	}
	return s.getByKey(ctx, key)
}
func (s MySQLStore) SetActive(ctx context.Context, key string, active bool) (Config, error) {
	_, err := s.db.ExecContext(ctx, "INSERT INTO system_configuration (`key`,value,description,is_active,created_at,updated_at) VALUES (?,'','',?,NOW(),NOW()) ON DUPLICATE KEY UPDATE is_active=VALUES(is_active),updated_at=NOW()", key, active)
	if err != nil {
		return Config{}, err
	}
	return s.getByKey(ctx, key)
}
func (s MySQLStore) get(ctx context.Context, id int64) (Config, error) {
	var c Config
	var active int
	err := s.db.QueryRowContext(ctx, "SELECT id,`key`,value,COALESCE(description,''),is_active FROM system_configuration WHERE id=?", id).Scan(&c.ID, &c.Key, &c.Value, &c.Description, &active)
	c.Active = active == 1
	return c, err
}
func (s MySQLStore) getByKey(ctx context.Context, key string) (Config, error) {
	var c Config
	var active int
	err := s.db.QueryRowContext(ctx, "SELECT id,`key`,value,COALESCE(description,''),is_active FROM system_configuration WHERE `key`=?", key).Scan(&c.ID, &c.Key, &c.Value, &c.Description, &active)
	c.Active = active == 1
	return c, err
}

var _ Store = MySQLStore{}
