package serviceconfig

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context) ([]ServiceConfig, error) {
	rows, err := s.db.QueryContext(ctx, serviceSelect+" ORDER BY category,name")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []ServiceConfig{}
	for rows.Next() {
		var config ServiceConfig
		if err = scanService(rows, &config); err != nil {
			return nil, err
		}
		out = append(out, config)
	}
	return out, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (ServiceConfig, error) {
	var config ServiceConfig
	err := scanService(s.db.QueryRowContext(ctx, serviceSelect+" WHERE id=?", id), &config)
	return config, err
}
func (s MySQLStore) Save(ctx context.Context, config ServiceConfig) (ServiceConfig, error) {
	args := serviceArgs(config)
	if config.ID > 0 {
		args = append(args, config.ID)
		result, err := s.db.ExecContext(ctx, "UPDATE system_service_config SET name=?,category=?,provider=?,api_key=?,api_secret=?,base_url=?,template_id=?,sign_name=?,request_rate_limit=?,max_audio_size=?,supported_formats=?,extra_config=?,is_enabled=?,status=?,description=?,updated_at=NOW() WHERE id=?", args...)
		if err != nil {
			return config, err
		}
		if count, _ := result.RowsAffected(); count == 0 {
			return config, sql.ErrNoRows
		}
		return s.Get(ctx, config.ID)
	}
	result, err := s.db.ExecContext(ctx, "INSERT INTO system_service_config (name,category,provider,api_key,api_secret,base_url,template_id,sign_name,request_rate_limit,max_audio_size,supported_formats,extra_config,is_enabled,status,description,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(),NOW())", args...)
	if err != nil {
		return config, err
	}
	config.ID, _ = result.LastInsertId()
	return s.Get(ctx, config.ID)
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM system_service_config WHERE id=?", id)
	if err != nil {
		return err
	}
	if count, _ := result.RowsAffected(); count == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func (s MySQLStore) SetEnabled(ctx context.Context, id int64, enabled bool) (ServiceConfig, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_service_config SET is_enabled=?,status=?,updated_at=NOW() WHERE id=?", enabled, statusFor(enabled), id)
	if err != nil {
		return ServiceConfig{}, err
	}
	if count, _ := result.RowsAffected(); count == 0 {
		return ServiceConfig{}, sql.ErrNoRows
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) RecordTest(ctx context.Context, id int64, status, lastError string) (ServiceConfig, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_service_config SET status=?,last_error=?,last_test_time=NOW(),updated_at=NOW() WHERE id=?", status, lastError, id)
	if err != nil {
		return ServiceConfig{}, err
	}
	if count, _ := result.RowsAffected(); count == 0 {
		return ServiceConfig{}, sql.ErrNoRows
	}
	return s.Get(ctx, id)
}

const serviceSelect = "SELECT id,name,category,provider,api_key,api_secret,base_url,template_id,sign_name,request_rate_limit,max_audio_size,supported_formats,extra_config,is_enabled,status,last_test_time,last_error,description FROM system_service_config"

type scanner interface{ Scan(...any) error }

func scanService(row scanner, config *ServiceConfig) error {
	var enabled int
	var tested sql.NullTime
	if err := row.Scan(&config.ID, &config.Name, &config.Category, &config.Provider, &config.APIKey, &config.APISecret, &config.BaseURL, &config.TemplateID, &config.SignName, &config.RequestRateLimit, &config.MaxAudioSize, &config.SupportedFormats, &config.ExtraConfig, &enabled, &config.Status, &tested, &config.LastError, &config.Description); err != nil {
		return err
	}
	config.Enabled = enabled == 1
	if tested.Valid {
		config.LastTestTime = &tested.Time
	}
	return nil
}
func serviceArgs(config ServiceConfig) []any {
	return []any{config.Name, config.Category, config.Provider, config.APIKey, config.APISecret, config.BaseURL, config.TemplateID, config.SignName, config.RequestRateLimit, config.MaxAudioSize, config.SupportedFormats, config.ExtraConfig, config.Enabled, config.Status, config.Description}
}

var _ Store = MySQLStore{}
