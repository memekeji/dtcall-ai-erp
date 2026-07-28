package auth

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"
)

type fakeAuditDB struct {
	query string
	args  []any
	err   error
}

func (db *fakeAuditDB) ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error) {
	db.query = query
	db.args = args
	return nil, db.err
}

func TestMySQLLoginAuditLoggerWritesLegacyAdminLog(t *testing.T) {
	db := &fakeAuditDB{}
	logger := NewMySQLLoginAuditLogger(db)
	record := LoginAuditRecord{
		AdminID:   7,
		Username:  "admin",
		Title:     "用户登录",
		Content:   "用户 管理员 登录系统",
		IP:        "198.51.100.9",
		UserAgent: "dtcall-test-agent",
	}

	if err := logger.LogLogin(context.Background(), record); err != nil {
		t.Fatalf("write login audit: %v", err)
	}
	if !strings.Contains(db.query, "INSERT INTO mimu_admin_log") || !strings.Contains(db.query, "create_time") {
		t.Fatalf("login audit must target legacy table with its timestamp, got %q", db.query)
	}
	if len(db.args) != 6 || db.args[0] != int64(7) || db.args[1] != "admin" || db.args[2] != "用户登录" || db.args[3] != "用户 管理员 登录系统" || db.args[4] != "198.51.100.9" || db.args[5] != "dtcall-test-agent" {
		t.Fatalf("unexpected legacy login audit arguments: %#v", db.args)
	}
}

func TestMySQLLoginAuditLoggerReturnsDatabaseError(t *testing.T) {
	expected := errors.New("database unavailable")
	logger := NewMySQLLoginAuditLogger(&fakeAuditDB{err: expected})
	if err := logger.LogLogin(context.Background(), LoginAuditRecord{}); !errors.Is(err, expected) {
		t.Fatalf("expected database error, got %v", err)
	}
}
