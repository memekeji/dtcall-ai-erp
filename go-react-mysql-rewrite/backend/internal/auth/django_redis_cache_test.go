package auth

import (
	"bytes"
	"encoding/hex"
	"testing"
)

func TestDjangoRedisCacheValueMatchesDefaultPickleSerializer(t *testing.T) {
	if got := hex.EncodeToString(djangoRedisCacheInt(20)); got != "80044b142e" {
		t.Fatalf("Django cache integer pickle mismatch: %s", got)
	}
	if got := hex.EncodeToString(djangoRedisCacheBool(true)); got != "8004882e" {
		t.Fatalf("Django cache boolean pickle mismatch: %s", got)
	}
	value, err := parseDjangoRedisCacheInt([]byte{0x80, 0x04, 0x4b, 0x14, 0x2e})
	if err != nil || value != 20 {
		t.Fatalf("expected Django cache integer 20, got %d, %v", value, err)
	}
	if bytes.Equal(djangoRedisCacheBool(true), []byte("1")) {
		t.Fatal("Django cache booleans must not be stored as raw Redis text")
	}
}
