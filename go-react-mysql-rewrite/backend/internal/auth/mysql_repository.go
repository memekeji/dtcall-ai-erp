package auth

import (
	"context"
	"database/sql"
	"errors"
)

type rowScanner interface {
	Scan(dest ...any) error
}

type queryRowContext interface {
	QueryRowContext(ctx context.Context, query string, args ...any) rowScanner
}

type MySQLCredentialRepository struct {
	db queryRowContext
}

func NewMySQLCredentialRepository(db queryRowContext) MySQLCredentialRepository {
	return MySQLCredentialRepository{db: db}
}

func NewMySQLCredentialRepositoryFromDB(db *sql.DB) MySQLCredentialRepository {
	return NewMySQLCredentialRepository(sqlDBAdapter{db: db})
}

type sqlDBAdapter struct {
	db *sql.DB
}

func (adapter sqlDBAdapter) QueryRowContext(ctx context.Context, query string, args ...any) rowScanner {
	return adapter.db.QueryRowContext(ctx, query, args...)
}

func (repository MySQLCredentialRepository) FindByUsername(ctx context.Context, username string) (UserCredential, error) {
	const query = `
SELECT id, username, name, pwd, password, status
FROM mimu_admin
WHERE username = ?
LIMIT 1`

	var credential UserCredential
	err := repository.db.QueryRowContext(ctx, query, username).Scan(
		&credential.ID,
		&credential.Username,
		&credential.Name,
		&credential.PasswordHash,
		&credential.DjangoPasswordHash,
		&credential.Status,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return UserCredential{}, ErrUserNotFound
	}
	if err != nil {
		return UserCredential{}, err
	}
	return credential, nil
}

func (repository MySQLCredentialRepository) FindByID(ctx context.Context, id int64) (UserCredential, error) {
	const query = `
SELECT id, username, name, pwd, password, status
FROM mimu_admin
WHERE id = ?
LIMIT 1`

	var credential UserCredential
	err := repository.db.QueryRowContext(ctx, query, id).Scan(
		&credential.ID,
		&credential.Username,
		&credential.Name,
		&credential.PasswordHash,
		&credential.DjangoPasswordHash,
		&credential.Status,
	)
	if errors.Is(err, sql.ErrNoRows) {
		return UserCredential{}, ErrUserNotFound
	}
	if err != nil {
		return UserCredential{}, err
	}
	return credential, nil
}
