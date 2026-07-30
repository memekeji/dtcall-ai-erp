package auth

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
	"strconv"
	"time"
)

const (
	LegacySessionCookieName = "sessionid"
	LegacySessionMaxAge     = 7200
)

type LegacySession struct {
	ID            string
	AdminID       int64
	AdminName     string
	AdminUsername string
}

type LegacySessionIssuer interface {
	Issue(ctx context.Context, user AuthenticateResult) (LegacySession, error)
}

type DjangoSessionStore interface {
	SetIfAbsent(ctx context.Context, key string, value []byte, ttl time.Duration) (bool, error)
}

type DjangoSessionIssuer struct {
	store        DjangoSessionStore
	secretKey    string
	newSessionID func() (string, error)
}

func NewDjangoRedisSessionIssuer(store DjangoSessionStore, secretKey string) DjangoSessionIssuer {
	return newDjangoSessionIssuer(store, secretKey, randomLegacySessionID)
}

func newDjangoSessionIssuer(store DjangoSessionStore, secretKey string, newSessionID func() (string, error)) DjangoSessionIssuer {
	return DjangoSessionIssuer{store: store, secretKey: secretKey, newSessionID: newSessionID}
}

func (issuer DjangoSessionIssuer) Issue(ctx context.Context, user AuthenticateResult) (LegacySession, error) {
	if issuer.secretKey == "" {
		return LegacySession{}, errors.New("DJANGO_SECRET_KEY is required for Django session compatibility")
	}
	if issuer.store == nil || issuer.newSessionID == nil {
		return LegacySession{}, errors.New("Django session issuer is not configured")
	}

	value := djangoSessionPickle(user, issuer.secretKey)
	for attempt := 0; attempt < 10; attempt++ {
		sessionID, err := issuer.newSessionID()
		if err != nil {
			return LegacySession{}, err
		}
		created, err := issuer.store.SetIfAbsent(ctx, djangoSessionCacheKey(sessionID), value, LegacySessionMaxAge*time.Second)
		if err != nil {
			return LegacySession{}, err
		}
		if created {
			return LegacySession{ID: sessionID, AdminID: user.UserID, AdminName: user.Name, AdminUsername: user.Username}, nil
		}
	}

	return LegacySession{}, errors.New("unable to allocate a unique Django session id")
}

func djangoSessionCacheKey(sessionID string) string {
	return ":1:django.contrib.sessions.cache" + sessionID
}

func randomLegacySessionID() (string, error) {
	const alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
	const length = 32

	bytes := make([]byte, length)
	if _, err := rand.Read(bytes); err != nil {
		return "", err
	}
	for index, value := range bytes {
		bytes[index] = alphabet[int(value)%len(alphabet)]
	}
	return string(bytes), nil
}

func djangoSessionPickle(user AuthenticateResult, secretKey string) []byte {
	values := []any{
		"_auth_user_id", strconv.FormatInt(user.UserID, 10),
		"_auth_user_backend", "apps.user.auth_backend.AdminAuthBackend",
		"_auth_user_hash", djangoSessionAuthHash(user.DjangoPasswordHash, secretKey),
		"admin_id", user.UserID,
		"admin_name", user.Name,
		"admin_username", user.Username,
	}

	body := []byte{'}', 0x94, '('}
	for index := 0; index < len(values); index += 2 {
		body = appendPickleString(body, values[index].(string))
		switch value := values[index+1].(type) {
		case string:
			body = appendPickleString(body, value)
		case int64:
			body = appendPickleInt(body, value)
		default:
			panic(fmt.Sprintf("unsupported Django session value type %T", value))
		}
	}
	body = append(body, 'u', '.')

	result := []byte{0x80, 0x04, 0x95}
	frameLength := make([]byte, 8)
	binary.LittleEndian.PutUint64(frameLength, uint64(len(body)))
	result = append(result, frameLength...)
	return append(result, body...)
}

func appendPickleString(target []byte, value string) []byte {
	encoded := []byte(value)
	if len(encoded) < 256 {
		target = append(target, 0x8c, byte(len(encoded)))
	} else {
		target = append(target, 'X')
		length := make([]byte, 4)
		binary.LittleEndian.PutUint32(length, uint32(len(encoded)))
		target = append(target, length...)
	}
	target = append(target, encoded...)
	return append(target, 0x94)
}

func appendPickleInt(target []byte, value int64) []byte {
	if value >= 0 && value <= 0xff {
		return append(target, 'K', byte(value))
	}
	if value >= 0 && value <= 0xffff {
		return append(target, 'M', byte(value), byte(value>>8))
	}
	if value >= -2147483648 && value <= 2147483647 {
		target = append(target, 'J')
		encoded := make([]byte, 4)
		binary.LittleEndian.PutUint32(encoded, uint32(int32(value)))
		return append(target, encoded...)
	}
	return append(target, []byte(fmt.Sprintf("L%dL\n", value))...)
}

func djangoSessionAuthHash(passwordHash string, secretKey string) string {
	const keySalt = "django.contrib.auth.models.AbstractBaseUser.get_session_auth_hash"
	key := sha256.Sum256([]byte(keySalt + secretKey))
	signature := hmac.New(sha256.New, key[:])
	_, _ = signature.Write([]byte(passwordHash))
	return fmt.Sprintf("%x", signature.Sum(nil))
}
