package password

import (
	"crypto/hmac"
	"crypto/pbkdf2"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"strconv"
	"strings"
)

var ErrInvalidDjangoPasswordHash = errors.New("invalid django password hash")

func VerifyDjangoPBKDF2SHA256(plain string, encoded string) (bool, error) {
	parts := strings.Split(encoded, "$")
	if len(parts) != 4 || parts[0] != "pbkdf2_sha256" {
		return false, ErrInvalidDjangoPasswordHash
	}

	iterations, err := strconv.Atoi(parts[1])
	if err != nil || iterations <= 0 {
		return false, ErrInvalidDjangoPasswordHash
	}

	expected, err := base64.StdEncoding.DecodeString(parts[3])
	if err != nil || len(expected) == 0 {
		return false, ErrInvalidDjangoPasswordHash
	}

	derived, err := pbkdf2.Key(sha256.New, plain, []byte(parts[2]), iterations, len(expected))
	if err != nil {
		return false, err
	}

	return hmac.Equal(derived, expected), nil
}
