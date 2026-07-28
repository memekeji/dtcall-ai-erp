package auth

import "testing"

func TestPermissionSetNormalizesLegacyCodes(t *testing.T) {
	permissions := NewPermissionSet([]string{"user.view_role", "customer.view_customer"}, false)
	if !permissions.Allows("view_role") || !permissions.Allows("user.view_role") || !permissions.Allows("customer.view_customer") {
		t.Fatalf("expected legacy permission codes to be allowed: %#v", permissions)
	}
	if permissions.Allows("delete_role") {
		t.Fatalf("unexpected permission grant: %#v", permissions)
	}
}

func TestPermissionSetSuperuserAllowsEveryCode(t *testing.T) {
	permissions := NewPermissionSet(nil, true)
	if !permissions.Allows("user.delete_role") || !permissions.Allows("anything") {
		t.Fatal("superuser must bypass permission-code checks")
	}
}

func TestPermissionSetTreatsLegacyWildcardAsSuperuser(t *testing.T) {
	permissions := NewPermissionSet([]string{"*"}, false)
	if !permissions.Allows("user.delete_role") {
		t.Fatal("legacy wildcard permission must allow every code")
	}
}
