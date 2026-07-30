package auth

import (
	"context"
	"database/sql"
	"strings"
)

type captchaDB interface {
	QueryRowContext(ctx context.Context, query string, args ...any) rowScanner
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
}

type MySQLCaptchaVerifier struct {
	db captchaDB
}

func NewMySQLCaptchaVerifier(db captchaDB) MySQLCaptchaVerifier {
	return MySQLCaptchaVerifier{db: db}
}

func NewMySQLCaptchaVerifierFromDB(db *sql.DB) MySQLCaptchaVerifier {
	return NewMySQLCaptchaVerifier(captchaSQLDBAdapter{db: db})
}

type captchaSQLDBAdapter struct {
	db *sql.DB
}

func (adapter captchaSQLDBAdapter) QueryRowContext(ctx context.Context, query string, args ...any) rowScanner {
	return adapter.db.QueryRowContext(ctx, query, args...)
}

func (adapter captchaSQLDBAdapter) ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error) {
	return adapter.db.ExecContext(ctx, query, args...)
}

func (verifier MySQLCaptchaVerifier) Verify(ctx context.Context, value string, key string) bool {
	key = strings.TrimSpace(key)
	value = strings.ToLower(strings.TrimSpace(value))
	if key == "" || value == "" {
		return false
	}

	const findQuery = `
SELECT response
FROM captcha_captchastore
WHERE hashkey = ? AND expiration > NOW()
LIMIT 1`

	var response string
	if err := verifier.db.QueryRowContext(ctx, findQuery, key).Scan(&response); err != nil {
		return false
	}
	if response != value {
		return false
	}

	const deleteQuery = `DELETE FROM captcha_captchastore WHERE hashkey = ?`
	_, err := verifier.db.ExecContext(ctx, deleteQuery, key)
	return err == nil
}
