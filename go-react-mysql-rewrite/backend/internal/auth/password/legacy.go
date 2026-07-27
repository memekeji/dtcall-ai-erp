package password

import (
	"errors"
	"strings"
)

var ErrUnknownLegacyPasswordAlgorithm = errors.New("unknown legacy password algorithm")

func VerifyLegacyPassword(plain string, encoded string) (bool, error) {
	if strings.HasPrefix(encoded, "!") {
		return false, nil
	}
	if strings.HasPrefix(encoded, "pbkdf2_sha256$") {
		return VerifyDjangoPBKDF2SHA256(plain, encoded)
	}
	return false, ErrUnknownLegacyPasswordAlgorithm
}
