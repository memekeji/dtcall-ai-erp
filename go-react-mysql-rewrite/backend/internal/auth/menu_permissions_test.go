package auth

import "testing"

func TestLegacyMenuPermissionsLoadsGeneratedMapping(t *testing.T) {
	mapping, err := LegacyMenuPermissions()
	if err != nil {
		t.Fatalf("load generated menu permissions: %v", err)
	}
	if mapping["/user/group/"] != "view_role" || len(mapping) < 200 {
		t.Fatalf("unexpected generated mapping: %d entries", len(mapping))
	}
}
