package auth

import (
	"context"
	"database/sql"
)

type LoginAuditRecord struct {
	AdminID   int64
	Username  string
	Title     string
	Content   string
	IP        string
	UserAgent string
}

type LoginAuditLogger interface {
	LogLogin(ctx context.Context, record LoginAuditRecord) error
}

type loginAuditDB interface {
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
}

type MySQLLoginAuditLogger struct {
	db loginAuditDB
}

func NewMySQLLoginAuditLogger(db loginAuditDB) MySQLLoginAuditLogger {
	return MySQLLoginAuditLogger{db: db}
}

func NewMySQLLoginAuditLoggerFromDB(db *sql.DB) MySQLLoginAuditLogger {
	return NewMySQLLoginAuditLogger(db)
}

func (logger MySQLLoginAuditLogger) LogLogin(ctx context.Context, record LoginAuditRecord) error {
	const query = `
INSERT INTO mimu_admin_log (admin_id, username, title, content, ip, user_agent, create_time)
VALUES (?, ?, ?, ?, ?, ?, NOW())`
	_, err := logger.db.ExecContext(ctx, query,
		record.AdminID,
		record.Username,
		record.Title,
		record.Content,
		record.IP,
		record.UserAgent,
	)
	return err
}
