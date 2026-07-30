package auth

import (
	"context"
	"errors"

	"dtcall-rewrite/backend/internal/auth/password"
)

const (
	UserStatusPending  = -1
	UserStatusDisabled = 0
	UserStatusActive   = 1
	UserStatusLeft     = 2
)

var ErrUserNotFound = errors.New("user not found")

type UserCredential struct {
	ID                 int64
	Username           string
	Name               string
	PasswordHash       string
	DjangoPasswordHash string
	Status             int
}

type CredentialRepository interface {
	FindByUsername(ctx context.Context, username string) (UserCredential, error)
}

type Service struct {
	repository CredentialRepository
}

type AuthenticateResult struct {
	Authenticated      bool
	UserID             int64
	Username           string
	Name               string
	DjangoPasswordHash string
	RedirectURL        string
}

func NewService(repository CredentialRepository) Service {
	return Service{repository: repository}
}

func (service Service) Authenticate(ctx context.Context, username string, plainPassword string) (AuthenticateResult, error) {
	user, err := service.repository.FindByUsername(ctx, username)
	if errors.Is(err, ErrUserNotFound) {
		return AuthenticateResult{}, nil
	}
	if err != nil {
		return AuthenticateResult{}, err
	}
	if user.Status != UserStatusActive {
		return AuthenticateResult{}, nil
	}

	ok, err := password.VerifyLegacyPassword(plainPassword, user.PasswordHash)
	if err != nil {
		return AuthenticateResult{}, err
	}
	if !ok {
		return AuthenticateResult{}, nil
	}

	return AuthenticateResult{
		Authenticated:      true,
		UserID:             user.ID,
		Username:           user.Username,
		Name:               user.Name,
		DjangoPasswordHash: user.DjangoPasswordHash,
		RedirectURL:        "/home/main/",
	}, nil
}
