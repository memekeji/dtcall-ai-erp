package backupcore

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context) ([]Backup, error) {
	rows, err := s.db.QueryContext(ctx, backupSelect+" ORDER BY created_at DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Backup{}
	for rows.Next() {
		var item Backup
		if err = scanBackup(rows, &item); err != nil {
			return nil, err
		}
		out = append(out, item)
	}
	return out, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Backup, error) {
	var item Backup
	err := scanBackup(s.db.QueryRowContext(ctx, backupSelect+" WHERE id=?", id), &item)
	return item, err
}
func (s MySQLStore) Create(ctx context.Context, item Backup) (Backup, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO system_backup (name,backup_type,file_path,status,verification_status,error_message,description,created_at) VALUES (?,?,?,'running','pending','',?,NOW(6))", item.Name, item.BackupType, "", item.Description)
	if err != nil {
		return item, err
	}
	item.ID, _ = result.LastInsertId()
	return item, nil
}
func (s MySQLStore) UpdateCheck(ctx context.Context, item Backup) error {
	_, err := s.db.ExecContext(ctx, "UPDATE system_backup SET file_path=?,file_size=?,checksum_sha256=?,status=?,verification_status=?,error_message=?,last_drill_at=?,drill_status=?,drill_message=?,completed_at=CASE WHEN ?='completed' THEN NOW(6) ELSE completed_at END,verified_at=CASE WHEN ?='verified' THEN NOW(6) ELSE verified_at END WHERE id=?", item.FilePath, item.FileSize, item.Checksum, item.Status, item.VerificationStatus, item.ErrorMessage, item.LastDrillAt, item.DrillStatus, item.DrillMessage, item.Status, item.VerificationStatus, item.ID)
	return err
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM system_backup WHERE id=?", id)
	if err != nil {
		return err
	}
	if n, _ := result.RowsAffected(); n == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func (s MySQLStore) ListPolicies(ctx context.Context) ([]Policy, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,is_active,`interval`,hour,minute,week_day,month_day,keep_count,backup_type,description FROM system_backup_policy ORDER BY created_at DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Policy{}
	for rows.Next() {
		var p Policy
		var active int
		if err = rows.Scan(&p.ID, &p.Name, &active, &p.Interval, &p.Hour, &p.Minute, &p.WeekDay, &p.MonthDay, &p.KeepCount, &p.BackupType, &p.Description); err != nil {
			return nil, err
		}
		p.Active = active == 1
		out = append(out, p)
	}
	return out, rows.Err()
}
func (s MySQLStore) SavePolicy(ctx context.Context, p Policy) (Policy, error) {
	if p.ID > 0 {
		_, err := s.db.ExecContext(ctx, "UPDATE system_backup_policy SET name=?,is_active=?,`interval`=?,hour=?,minute=?,week_day=?,month_day=?,keep_count=?,backup_type=?,description=?,updated_at=NOW(6) WHERE id=?", p.Name, p.Active, p.Interval, p.Hour, p.Minute, p.WeekDay, p.MonthDay, p.KeepCount, p.BackupType, p.Description, p.ID)
		return p, err
	}
	result, err := s.db.ExecContext(ctx, "INSERT INTO system_backup_policy (name,is_active,`interval`,hour,minute,week_day,month_day,keep_count,backup_type,description,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", p.Name, p.Active, p.Interval, p.Hour, p.Minute, p.WeekDay, p.MonthDay, p.KeepCount, p.BackupType, p.Description)
	if err != nil {
		return p, err
	}
	p.ID, _ = result.LastInsertId()
	return p, nil
}
func (s MySQLStore) DeletePolicy(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM system_backup_policy WHERE id=?", id)
	if err != nil {
		return err
	}
	if n, _ := result.RowsAffected(); n == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func (s MySQLStore) TogglePolicy(ctx context.Context, id int64, active bool) (Policy, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_backup_policy SET is_active=?,updated_at=NOW(6) WHERE id=?", active, id)
	if err != nil {
		return Policy{}, err
	}
	if n, _ := result.RowsAffected(); n == 0 {
		return Policy{}, sql.ErrNoRows
	}
	return Policy{ID: id, Active: active}, nil
}

const backupSelect = "SELECT id,name,backup_type,file_path,file_size,checksum_sha256,status,verification_status,error_message,description,completed_at,last_drill_at,drill_status,drill_message,created_at FROM system_backup"

type scanner interface{ Scan(...any) error }

func scanBackup(row scanner, item *Backup) error {
	var completed, drill, created sql.NullTime
	err := row.Scan(&item.ID, &item.Name, &item.BackupType, &item.FilePath, &item.FileSize, &item.Checksum, &item.Status, &item.VerificationStatus, &item.ErrorMessage, &item.Description, &completed, &drill, &item.DrillStatus, &item.DrillMessage, &created)
	if completed.Valid {
		item.CompletedAt = &completed.Time
	}
	if drill.Valid {
		item.LastDrillAt = &drill.Time
	}
	if created.Valid {
		item.CreatedAt = &created.Time
	}
	return err
}

var _ Store = MySQLStore{}
