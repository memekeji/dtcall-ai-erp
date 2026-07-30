package auth

import (
	"bytes"
	"context"
	"crypto/subtle"
	"encoding/binary"
	"errors"
	"fmt"
	"strconv"
	"time"
)

var ErrInvalidLegacySession = errors.New("invalid legacy session")

type DjangoSessionReadStore interface {
	Get(ctx context.Context, key string) ([]byte, error)
	Expire(ctx context.Context, key string, ttl time.Duration) error
	Delete(ctx context.Context, keys ...string) error
}

type SessionUserRepository interface {
	FindByID(ctx context.Context, id int64) (UserCredential, error)
}

type DjangoSessionReader struct {
	store      DjangoSessionReadStore
	repository SessionUserRepository
	secretKey  string
}

func NewDjangoSessionReader(store DjangoSessionReadStore, repository SessionUserRepository, secretKey string) DjangoSessionReader {
	return DjangoSessionReader{store: store, repository: repository, secretKey: secretKey}
}

func (reader DjangoSessionReader) Read(ctx context.Context, sessionID string) (LegacySession, error) {
	if len(sessionID) < 8 || len(sessionID) > 128 || reader.secretKey == "" {
		return LegacySession{}, ErrInvalidLegacySession
	}
	key := djangoSessionCacheKey(sessionID)
	value, err := reader.store.Get(ctx, key)
	if err != nil {
		return LegacySession{}, err
	}
	if len(value) == 0 {
		return LegacySession{}, ErrInvalidLegacySession
	}

	authUserID, err := pickleString(value, "_auth_user_id")
	if err != nil {
		return reader.invalidate(ctx, key)
	}
	authHash, err := pickleString(value, "_auth_user_hash")
	if err != nil {
		return reader.invalidate(ctx, key)
	}
	backend, err := pickleString(value, "_auth_user_backend")
	if err != nil || backend != "apps.user.auth_backend.AdminAuthBackend" {
		return reader.invalidate(ctx, key)
	}
	adminID, err := pickleInt(value, "admin_id")
	if err != nil || strconv.FormatInt(adminID, 10) != authUserID {
		return reader.invalidate(ctx, key)
	}

	user, err := reader.repository.FindByID(ctx, adminID)
	if errors.Is(err, ErrUserNotFound) {
		return reader.invalidate(ctx, key)
	}
	if err != nil {
		return LegacySession{}, err
	}
	expectedHash := djangoSessionAuthHash(user.DjangoPasswordHash, reader.secretKey)
	if user.Status != UserStatusActive || subtle.ConstantTimeCompare([]byte(authHash), []byte(expectedHash)) != 1 {
		return reader.invalidate(ctx, key)
	}
	if err := reader.store.Expire(ctx, key, LegacySessionMaxAge*time.Second); err != nil {
		return LegacySession{}, err
	}
	return LegacySession{ID: sessionID, AdminID: user.ID, AdminName: user.Name, AdminUsername: user.Username}, nil
}

func (reader DjangoSessionReader) Delete(ctx context.Context, sessionID string) error {
	if sessionID == "" {
		return nil
	}
	return reader.store.Delete(ctx, djangoSessionCacheKey(sessionID))
}

func (reader DjangoSessionReader) invalidate(ctx context.Context, key string) (LegacySession, error) {
	_ = reader.store.Delete(ctx, key)
	return LegacySession{}, ErrInvalidLegacySession
}

func pickleString(data []byte, key string) (string, error) {
	value, err := pickleScalarAfterKey(data, key)
	if err != nil {
		return "", err
	}
	text, ok := value.(string)
	if !ok {
		return "", fmt.Errorf("pickle key %q is not a string", key)
	}
	return text, nil
}

func pickleInt(data []byte, key string) (int64, error) {
	value, err := pickleScalarAfterKey(data, key)
	if err != nil {
		return 0, err
	}
	number, ok := value.(int64)
	if !ok {
		return 0, fmt.Errorf("pickle key %q is not an integer", key)
	}
	return number, nil
}

func pickleScalarAfterKey(data []byte, key string) (any, error) {
	if len(data) < 4 || data[0] != 0x80 || (data[1] != 0x04 && data[1] != 0x05) || data[len(data)-1] != '.' {
		return nil, errors.New("unsupported Django session pickle")
	}
	encodedKey := append([]byte{0x8c, byte(len(key))}, []byte(key)...)
	index := bytes.Index(data, encodedKey)
	if index < 0 {
		return nil, fmt.Errorf("pickle key %q not found", key)
	}
	offset := index + len(encodedKey)
	if offset < len(data) && data[offset] == 0x94 {
		offset++
	}
	return parsePickleScalar(data, offset)
}

func parsePickleScalar(data []byte, offset int) (any, error) {
	if offset >= len(data) {
		return nil, errors.New("missing pickle scalar")
	}
	switch data[offset] {
	case 0x8c:
		if offset+2 > len(data) {
			return nil, errors.New("truncated pickle string")
		}
		length := int(data[offset+1])
		start := offset + 2
		if start+length > len(data) {
			return nil, errors.New("truncated pickle string")
		}
		return string(data[start : start+length]), nil
	case 'X':
		if offset+5 > len(data) {
			return nil, errors.New("truncated pickle string")
		}
		length := int(binary.LittleEndian.Uint32(data[offset+1 : offset+5]))
		start := offset + 5
		if length < 0 || start+length > len(data) {
			return nil, errors.New("truncated pickle string")
		}
		return string(data[start : start+length]), nil
	case 'K':
		if offset+2 > len(data) {
			return nil, errors.New("truncated pickle integer")
		}
		return int64(data[offset+1]), nil
	case 'M':
		if offset+3 > len(data) {
			return nil, errors.New("truncated pickle integer")
		}
		return int64(binary.LittleEndian.Uint16(data[offset+1 : offset+3])), nil
	case 'J':
		if offset+5 > len(data) {
			return nil, errors.New("truncated pickle integer")
		}
		return int64(int32(binary.LittleEndian.Uint32(data[offset+1 : offset+5]))), nil
	default:
		return nil, fmt.Errorf("unsupported pickle scalar opcode %x", data[offset])
	}
}
