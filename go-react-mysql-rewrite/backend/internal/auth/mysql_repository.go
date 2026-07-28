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

func (repository MySQLCredentialRepository) FindByUsername(ctx context.Context, username string) (UserCredential, error) {
	const query = `
SELECT id, username, name, pwd, status
FROM mimu_admin
WHERE username = ?
LIMIT 1`

	var credential UserCredential
	err := repository.db.QueryRowContext(ctx, query, username).Scan(
		&credential.ID,
		&credential.Username,
		&credential.Name,
		&credential.PasswordHash,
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
