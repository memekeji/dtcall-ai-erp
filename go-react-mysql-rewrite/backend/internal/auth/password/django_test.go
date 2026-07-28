package password

import "testing"

const djangoPBKDF2Hash = "pbkdf2_sha256$390000$dtcall_salt$tfBPc3SkI+WqkvWVcIGs0VCwyeZSZhJ2H0i9RdBiz5g="

func TestVerifyDjangoPBKDF2SHA256AcceptsCorrectPassword(t *testing.T) {
	ok, err := VerifyDjangoPBKDF2SHA256("secret-pass", djangoPBKDF2Hash)
	if err != nil {
		t.Fatalf("verify password: %v", err)
	}
	if !ok {
		t.Fatal("expected correct password to verify")
	}
}

func TestVerifyDjangoPBKDF2SHA256RejectsWrongPassword(t *testing.T) {
	ok, err := VerifyDjangoPBKDF2SHA256("wrong-pass", djangoPBKDF2Hash)
	if err != nil {
		t.Fatalf("verify password: %v", err)
	}
	if ok {
		t.Fatal("expected wrong password to be rejected")
	}
}

func TestVerifyDjangoPBKDF2SHA256RejectsInvalidHash(t *testing.T) {
	ok, err := VerifyDjangoPBKDF2SHA256("secret-pass", "not-a-django-hash")
	if err == nil {
		t.Fatal("expected invalid hash error")
	}
	if ok {
		t.Fatal("invalid hash must not verify")
	}
}

func TestEncodeDjangoPBKDF2SHA256ProducesVerifiableHash(t *testing.T) {
	encoded, err := EncodeDjangoPBKDF2SHA256("new-secret")
	if err != nil {
		t.Fatalf("encode password: %v", err)
	}
	ok, err := VerifyDjangoPBKDF2SHA256("new-secret", encoded)
	if err != nil || !ok {
		t.Fatalf("encoded password must verify, ok=%v err=%v", ok, err)
	}
}
