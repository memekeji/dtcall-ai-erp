package auth

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"
)

type fakeCaptchaDB struct {
	query     string
	queryArgs []any
	row       rowScanner
	execQuery string
	execArgs  []any
	execErr   error
}

func (db *fakeCaptchaDB) QueryRowContext(ctx context.Context, query string, args ...any) rowScanner {
	db.query = query
	db.queryArgs = args
	return db.row
}

func (db *fakeCaptchaDB) ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error) {
	db.execQuery = query
	db.execArgs = args
	return nil, db.execErr
}

func TestMySQLCaptchaVerifierMatchesLowercaseResponseAndConsumesIt(t *testing.T) {
	db := &fakeCaptchaDB{row: fakeRow{values: []any{"ok"}}}
	verifier := NewMySQLCaptchaVerifier(db)

	if !verifier.Verify(context.Background(), " OK ", "captcha-key") {
		t.Fatal("expected legacy captcha to verify")
	}
	if !strings.Contains(db.query, "captcha_captchastore") || !strings.Contains(db.query, "expiration > NOW()") {
		t.Fatalf("captcha query must use the legacy table and expiration check, got %q", db.query)
	}
	if len(db.queryArgs) != 1 || db.queryArgs[0] != "captcha-key" {
		t.Fatalf("unexpected captcha lookup args: %#v", db.queryArgs)
	}
	if !strings.Contains(db.execQuery, "DELETE FROM captcha_captchastore") || len(db.execArgs) != 1 || db.execArgs[0] != "captcha-key" {
		t.Fatalf("successful captcha must be consumed once, query=%q args=%#v", db.execQuery, db.execArgs)
	}
}

func TestMySQLCaptchaVerifierDoesNotConsumeWrongOrExpiredCaptcha(t *testing.T) {
	t.Run("wrong response", func(t *testing.T) {
		db := &fakeCaptchaDB{row: fakeRow{values: []any{"ok"}}}
		verifier := NewMySQLCaptchaVerifier(db)
		if verifier.Verify(context.Background(), "wrong", "captcha-key") {
			t.Fatal("wrong captcha response must be rejected")
		}
		if db.execQuery != "" {
			t.Fatalf("wrong captcha must remain usable until expiry, got delete %q", db.execQuery)
		}
	})

	t.Run("expired or missing", func(t *testing.T) {
		db := &fakeCaptchaDB{row: fakeRow{err: sql.ErrNoRows}}
		verifier := NewMySQLCaptchaVerifier(db)
		if verifier.Verify(context.Background(), "ok", "captcha-key") {
			t.Fatal("expired captcha must be rejected")
		}
		if db.execQuery != "" {
			t.Fatalf("missing captcha must not be deleted, got %q", db.execQuery)
		}
	})

	t.Run("delete error", func(t *testing.T) {
		db := &fakeCaptchaDB{row: fakeRow{values: []any{"ok"}}, execErr: errors.New("delete failed")}
		verifier := NewMySQLCaptchaVerifier(db)
		if verifier.Verify(context.Background(), "ok", "captcha-key") {
			t.Fatal("captcha is not verified when its one-time consumption fails")
		}
	})
}
