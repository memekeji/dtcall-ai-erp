package auth

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"
)

type fakeQueryRowDB struct {
	query string
	args  []any
	row   rowScanner
}

func (db *fakeQueryRowDB) QueryRowContext(ctx context.Context, query string, args ...any) rowScanner {
	db.query = query
	db.args = args
	return db.row
}

type fakeRow struct {
	values []any
	err    error
}

func (row fakeRow) Scan(dest ...any) error {
	if row.err != nil {
		return row.err
	}
	for index, value := range row.values {
		switch target := dest[index].(type) {
		case *int64:
			*target = value.(int64)
		case *int:
			*target = value.(int)
		case *string:
			*target = value.(string)
		default:
			panic("unsupported scan target")
		}
	}
	return nil
}

func TestMySQLCredentialRepositoryFindByUsernameReadsLegacyAdminTable(t *testing.T) {
	db := &fakeQueryRowDB{
		row: fakeRow{values: []any{int64(7), "admin", "管理员", testDjangoHash, "django-auth-password-hash", UserStatusActive}},
	}
	repository := NewMySQLCredentialRepository(db)

	user, err := repository.FindByUsername(context.Background(), "admin")
	if err != nil {
		t.Fatalf("find user: %v", err)
	}

	if user.ID != 7 || user.Username != "admin" || user.Name != "管理员" || user.PasswordHash != testDjangoHash || user.DjangoPasswordHash != "django-auth-password-hash" {
		t.Fatalf("unexpected user credential: %#v", user)
	}
	if !strings.Contains(db.query, "FROM mimu_admin") || !strings.Contains(db.query, "pwd") || !strings.Contains(db.query, "password") {
		t.Fatalf("query must read legacy mimu_admin pwd and Django password columns, got %q", db.query)
	}
	if len(db.args) != 1 || db.args[0] != "admin" {
		t.Fatalf("expected username query arg, got %#v", db.args)
	}
}

func TestMySQLCredentialRepositoryMapsNoRowsToUserNotFound(t *testing.T) {
	db := &fakeQueryRowDB{row: fakeRow{err: sql.ErrNoRows}}
	repository := NewMySQLCredentialRepository(db)

	_, err := repository.FindByUsername(context.Background(), "missing")
	if !errors.Is(err, ErrUserNotFound) {
		t.Fatalf("expected ErrUserNotFound, got %v", err)
	}
}

func TestMySQLCredentialRepositoryReturnsUnexpectedScanError(t *testing.T) {
	expected := errors.New("scan failed")
	db := &fakeQueryRowDB{row: fakeRow{err: expected}}
	repository := NewMySQLCredentialRepository(db)

	_, err := repository.FindByUsername(context.Background(), "admin")
	if !errors.Is(err, expected) {
		t.Fatalf("expected scan error, got %v", err)
	}
}

func TestMySQLCredentialRepositoryFindByIDReadsActiveSessionUser(t *testing.T) {
	db := &fakeQueryRowDB{
		row: fakeRow{values: []any{int64(7), "admin", "管理员", testDjangoHash, "django-auth-password-hash", UserStatusActive}},
	}
	repository := NewMySQLCredentialRepository(db)

	user, err := repository.FindByID(context.Background(), 7)
	if err != nil {
		t.Fatalf("find session user: %v", err)
	}
	if user.ID != 7 || user.Username != "admin" || user.DjangoPasswordHash != "django-auth-password-hash" {
		t.Fatalf("unexpected session user: %#v", user)
	}
	if !strings.Contains(db.query, "WHERE id = ?") || len(db.args) != 1 || db.args[0] != int64(7) {
		t.Fatalf("expected mimu_admin id lookup, query=%q args=%#v", db.query, db.args)
	}
}
