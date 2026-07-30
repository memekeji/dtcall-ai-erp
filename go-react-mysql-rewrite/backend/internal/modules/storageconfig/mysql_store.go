package storageconfig

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(ctx context.Context) ([]StorageConfig, error) {
	rows, e := s.db.QueryContext(ctx, storageConfigSelect+" ORDER BY is_default DESC,name")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []StorageConfig{}
	for rows.Next() {
		var v StorageConfig
		if e = scanStorageConfig(rows, &v); e != nil {
			return nil, e
		}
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
	args := storageConfigArgs(v)
	if v.ID > 0 {
		args = append(args, v.ID)
		r, err := tx.ExecContext(ctx, "UPDATE system_storage_config SET name=?,storage_type=?,is_default=?,sync_to_local=?,access_key=?,secret_key=?,bucket_name=?,endpoint=?,region=?,domain=?,base_path=?,nas_host=?,nas_port=?,nas_share_path=?,webdav_url=?,webdav_username=?,webdav_password=?,local_path=?,max_file_size=?,allowed_extensions=?,status=?,description=?,updated_at=NOW() WHERE id=?", args...)
		if err != nil {
			return v, err
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return v, sql.ErrNoRows
		}
		return v, tx.Commit()
	}
	r, e := tx.ExecContext(ctx, "INSERT INTO system_storage_config (name,storage_type,is_default,sync_to_local,access_key,secret_key,bucket_name,endpoint,region,domain,base_path,nas_host,nas_port,nas_share_path,webdav_url,webdav_username,webdav_password,local_path,max_file_size,allowed_extensions,status,description,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(),NOW())", args...)
	if e != nil {
		return v, e
	}
	v.ID, _ = r.LastInsertId()
	return v, tx.Commit()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (StorageConfig, error) {
	var v StorageConfig
	e := scanStorageConfig(s.db.QueryRowContext(ctx, storageConfigSelect+" WHERE id=?", id), &v)
	return v, e
}
func (s MySQLStore) RecordTest(ctx context.Context, id int64, status, message string) error {
	r, e := s.db.ExecContext(ctx, "UPDATE system_storage_config SET status=?,last_error=?,last_test_time=NOW(),updated_at=NOW() WHERE id=?", status, message, id)
	if e != nil {
		return e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return sql.ErrNoRows
	}
	return nil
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
var _ TestResultStore = MySQLStore{}

const storageConfigSelect = "SELECT id,name,storage_type,is_default,sync_to_local,access_key,secret_key,bucket_name,endpoint,region,domain,base_path,nas_host,nas_port,nas_share_path,webdav_url,webdav_username,webdav_password,local_path,max_file_size,allowed_extensions,status,last_test_time,last_error,description FROM system_storage_config"

type storageConfigScanner interface{ Scan(...any) error }

func scanStorageConfig(row storageConfigScanner, v *StorageConfig) error {
	var defaultValue, syncLocal int
	var testedAt sql.NullTime
	if err := row.Scan(&v.ID, &v.Name, &v.StorageType, &defaultValue, &syncLocal, &v.AccessKey, &v.SecretKey, &v.BucketName, &v.Endpoint, &v.Region, &v.Domain, &v.BasePath, &v.NASHost, &v.NASPort, &v.NASSharePath, &v.WebDAVURL, &v.WebDAVUsername, &v.WebDAVPassword, &v.LocalPath, &v.MaxFileSize, &v.AllowedExtensions, &v.Status, &testedAt, &v.LastError, &v.Description); err != nil {
		return err
	}
	v.Default = defaultValue == 1
	v.SyncLocal = syncLocal == 1
	if testedAt.Valid {
		v.LastTestTime = &testedAt.Time
	}
	return nil
}
func storageConfigArgs(v StorageConfig) []any {
	return []any{v.Name, v.StorageType, v.Default, v.SyncLocal, v.AccessKey, v.SecretKey, v.BucketName, v.Endpoint, v.Region, v.Domain, v.BasePath, v.NASHost, v.NASPort, v.NASSharePath, v.WebDAVURL, v.WebDAVUsername, v.WebDAVPassword, v.LocalPath, v.MaxFileSize, v.AllowedExtensions, v.Status, v.Description}
}
