package password

import (
	"crypto/hmac"
	"crypto/pbkdf2"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"strconv"
	"strings"
)

var ErrInvalidDjangoPasswordHash = errors.New("invalid django password hash")

const djangoPBKDF2SHA256Iterations = 390000

// EncodeDjangoPBKDF2SHA256 produces the format used by Django's legacy
// password columns. Keeping pwd and password in this format lets both the
// Go login flow and Django session validation observe password changes.
func EncodeDjangoPBKDF2SHA256(plain string) (string, error) {
	saltBytes := make([]byte, 12)
	if _, err := rand.Read(saltBytes); err != nil {
		return "", err
	}
	salt := base64.RawURLEncoding.EncodeToString(saltBytes)
	derived, err := pbkdf2.Key(sha256.New, plain, []byte(salt), djangoPBKDF2SHA256Iterations, 32)
	if err != nil {
		return "", err
	}
	return "pbkdf2_sha256$" + strconv.Itoa(djangoPBKDF2SHA256Iterations) + "$" + salt + "$" + base64.StdEncoding.EncodeToString(derived), nil
}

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
