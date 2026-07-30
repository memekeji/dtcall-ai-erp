package auth

import (
	"context"
	"errors"
	"testing"
)

const testDjangoHash = "pbkdf2_sha256$390000$dtcall_salt$tfBPc3SkI+WqkvWVcIGs0VCwyeZSZhJ2H0i9RdBiz5g="

type fakeCredentialRepository struct {
	user UserCredential
	err  error
}

func (repo fakeCredentialRepository) FindByUsername(ctx context.Context, username string) (UserCredential, error) {
	if repo.err != nil {
		return UserCredential{}, repo.err
	}
	return repo.user, nil
}

func TestAuthenticateAcceptsActiveLegacyUser(t *testing.T) {
	service := NewService(fakeCredentialRepository{
		user: UserCredential{ID: 1, Username: "admin", Name: "管理员", PasswordHash: testDjangoHash, DjangoPasswordHash: "django-auth-password-hash", Status: UserStatusActive},
	})

	result, err := service.Authenticate(context.Background(), "admin", "secret-pass")
	if err != nil {
		t.Fatalf("authenticate: %v", err)
	}
	if !result.Authenticated || result.UserID != 1 || result.Username != "admin" || result.Name != "管理员" {
		t.Fatalf("expected authenticated user 1, got %#v", result)
	}
	if result.RedirectURL != "/home/main/" {
		t.Fatalf("expected legacy redirect url, got %q", result.RedirectURL)
	}
	if result.DjangoPasswordHash != "django-auth-password-hash" {
		t.Fatalf("expected Django auth password hash for session compatibility, got %q", result.DjangoPasswordHash)
	}
}

func TestAuthenticateRejectsWrongPassword(t *testing.T) {
	service := NewService(fakeCredentialRepository{
		user: UserCredential{ID: 1, Username: "admin", PasswordHash: testDjangoHash, Status: UserStatusActive},
	})

	result, err := service.Authenticate(context.Background(), "admin", "wrong-pass")
	if err != nil {
		t.Fatalf("authenticate: %v", err)
	}
	if result.Authenticated {
		t.Fatal("wrong password must not authenticate")
	}
}

func TestAuthenticateRejectsDisabledUser(t *testing.T) {
	service := NewService(fakeCredentialRepository{
		user: UserCredential{ID: 1, Username: "admin", PasswordHash: testDjangoHash, Status: UserStatusDisabled},
	})

	result, err := service.Authenticate(context.Background(), "admin", "secret-pass")
	if err != nil {
		t.Fatalf("authenticate: %v", err)
	}
	if result.Authenticated {
		t.Fatal("disabled user must not authenticate")
	}
}

func TestAuthenticateRejectsMissingUser(t *testing.T) {
	service := NewService(fakeCredentialRepository{err: ErrUserNotFound})

	result, err := service.Authenticate(context.Background(), "missing", "secret-pass")
	if err != nil {
		t.Fatalf("missing user should reject without leaking repository error: %v", err)
	}
	if result.Authenticated {
		t.Fatal("missing user must not authenticate")
	}
}

func TestAuthenticateReturnsUnexpectedRepositoryError(t *testing.T) {
	service := NewService(fakeCredentialRepository{err: errors.New("database down")})

	_, err := service.Authenticate(context.Background(), "admin", "secret-pass")
	if err == nil {
		t.Fatal("expected unexpected repository error")
	}
}
