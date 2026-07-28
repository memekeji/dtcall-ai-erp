package storageconfig

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(ctx context.Context) ([]StorageConfig, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,name,storage_type,is_default,sync_to_local,local_path,max_file_size,allowed_extensions,status,description FROM system_storage_config ORDER BY is_default DESC,name")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []StorageConfig{}
	for rows.Next() {
		var v StorageConfig
		var d, sl int
		if e = rows.Scan(&v.ID, &v.Name, &v.StorageType, &d, &sl, &v.LocalPath, &v.MaxFileSize, &v.AllowedExtensions, &v.Status, &v.Description); e != nil {
			return nil, e
		}
		v.Default = d == 1
		v.SyncLocal = sl == 1
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) Save(ctx context.Context, v StorageConfig) (StorageConfig, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return v, e
	}
	defer tx.Rollback()
	if v.Default {
		if _, e = tx.ExecContext(ctx, "UPDATE system_storage_config SET is_default=0 WHERE is_default=1"); e != nil {
			return v, e
		}
	}
	r, e := tx.ExecContext(ctx, "INSERT INTO system_storage_config (name,storage_type,is_default,sync_to_local,local_path,max_file_size,allowed_extensions,status,description,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,NOW(),NOW())", v.Name, v.StorageType, v.Default, v.SyncLocal, v.LocalPath, v.MaxFileSize, v.AllowedExtensions, v.Status, v.Description)
	if e != nil {
		return v, e
	}
	v.ID, _ = r.LastInsertId()
	return v, tx.Commit()
}
func (s MySQLStore) SetDefault(ctx context.Context, id int64) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	if _, e = tx.ExecContext(ctx, "UPDATE system_storage_config SET is_default=0 WHERE is_default=1"); e != nil {
		return e
	}
	r, e := tx.ExecContext(ctx, "UPDATE system_storage_config SET is_default=1,updated_at=NOW() WHERE id=?", id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return sql.ErrNoRows
	}
	return tx.Commit()
}
func (s MySQLStore) SetStatus(ctx context.Context, id int64, status string) error {
	r, e := s.db.ExecContext(ctx, "UPDATE system_storage_config SET status=?,updated_at=NOW() WHERE id=?", status, id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM system_storage_config WHERE id=?", id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
