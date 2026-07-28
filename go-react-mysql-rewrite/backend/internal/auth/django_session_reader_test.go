package auth

import (
	"context"
	"encoding/hex"
	"errors"
	"testing"
	"time"
)

type fakeDjangoSessionReaderStore struct {
	value      []byte
	err        error
	getKey     string
	expireKey  string
	expireTTL  time.Duration
	deletedKey string
}

func (store *fakeDjangoSessionReaderStore) Get(ctx context.Context, key string) ([]byte, error) {
	store.getKey = key
	return append([]byte(nil), store.value...), store.err
}

func (store *fakeDjangoSessionReaderStore) Expire(ctx context.Context, key string, ttl time.Duration) error {
	store.expireKey = key
	store.expireTTL = ttl
	return nil
}

func (store *fakeDjangoSessionReaderStore) Delete(ctx context.Context, keys ...string) error {
	if len(keys) > 0 {
		store.deletedKey = keys[0]
	}
	return nil
}

type fakeSessionUserRepository struct {
	user UserCredential
	err  error
	id   int64
}

func (repository *fakeSessionUserRepository) FindByID(ctx context.Context, id int64) (UserCredential, error) {
	repository.id = id
	return repository.user, repository.err
}

func TestDjangoSessionReaderValidatesUserAndRefreshesSlidingTTL(t *testing.T) {
	const sessionHex = "800495ec000000000000007d94288c0d5f617574685f757365725f6964948c0137948c125f617574685f757365725f6261636b656e64948c27617070732e757365722e617574685f6261636b656e642e41646d696e417574684261636b656e64948c0f5f617574685f757365725f68617368948c4034306165353235303563656163663764653864323566323433343033653966633135643066383636316634633235643761393638356163386539393161646361948c0861646d696e5f6964944b078c0a61646d696e5f6e616d65948c09e7aea1e79086e59198948c0e61646d696e5f757365726e616d65948c0561646d696e94752e"
	value, err := hex.DecodeString(sessionHex)
	if err != nil {
		t.Fatalf("decode fixture: %v", err)
	}

	store := &fakeDjangoSessionReaderStore{value: value}
	repository := &fakeSessionUserRepository{user: UserCredential{
		ID:                 7,
		Username:           "admin",
		Name:               "管理员",
		DjangoPasswordHash: "legacy-django-password-hash",
		Status:             UserStatusActive,
	}}
	reader := NewDjangoSessionReader(store, repository, "django-test-secret")

	session, err := reader.Read(context.Background(), "0123456789abcdef0123456789abcdef")
	if err != nil {
		t.Fatalf("read Django session: %v", err)
	}
	if session.AdminID != 7 || session.AdminUsername != "admin" || session.AdminName != "管理员" {
		t.Fatalf("unexpected current session: %#v", session)
	}
	if repository.id != 7 {
		t.Fatalf("expected session user 7 lookup, got %d", repository.id)
	}
	if store.getKey != ":1:django.contrib.sessions.cache0123456789abcdef0123456789abcdef" {
		t.Fatalf("unexpected cache lookup key: %q", store.getKey)
	}
	if store.expireKey != store.getKey || store.expireTTL != 2*time.Hour {
		t.Fatalf("expected Django sliding TTL refresh, key=%q ttl=%s", store.expireKey, store.expireTTL)
	}
}

func TestDjangoSessionReaderRejectsPasswordChangedSession(t *testing.T) {
	value := djangoSessionPickle(AuthenticateResult{
		UserID:             7,
		Username:           "admin",
		Name:               "管理员",
		DjangoPasswordHash: "old-password-hash",
	}, "django-test-secret")
	store := &fakeDjangoSessionReaderStore{value: value}
	repository := &fakeSessionUserRepository{user: UserCredential{
		ID:                 7,
		Username:           "admin",
		DjangoPasswordHash: "new-password-hash",
		Status:             UserStatusActive,
	}}
	reader := NewDjangoSessionReader(store, repository, "django-test-secret")

	_, err := reader.Read(context.Background(), "0123456789abcdef0123456789abcdef")
	if !errors.Is(err, ErrInvalidLegacySession) {
		t.Fatalf("expected changed password to invalidate session, got %v", err)
	}
	if store.deletedKey == "" {
		t.Fatal("invalid Django session must be removed from Redis")
	}
}
