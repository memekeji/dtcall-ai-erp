package password

import "testing"

func TestVerifyLegacyPasswordDispatchesDjangoPBKDF2SHA256(t *testing.T) {
	ok, err := VerifyLegacyPassword("secret-pass", djangoPBKDF2Hash)
	if err != nil {
		t.Fatalf("verify legacy password: %v", err)
	}
	if !ok {
		t.Fatal("expected correct legacy password to verify")
	}
}

func TestVerifyLegacyPasswordRejectsUnusableDjangoPassword(t *testing.T) {
	ok, err := VerifyLegacyPassword("secret-pass", "!unusable")
	if err != nil {
		t.Fatalf("unusable password should be a rejection without parsing error: %v", err)
	}
	if ok {
		t.Fatal("unusable password must not verify")
	}
}

func TestVerifyLegacyPasswordRejectsUnknownAlgorithm(t *testing.T) {
	ok, err := VerifyLegacyPassword("secret-pass", "argon2$abc")
	if err == nil {
		t.Fatal("expected unknown algorithm error")
	}
	if ok {
		t.Fatal("unknown algorithm must not verify")
	}
}
