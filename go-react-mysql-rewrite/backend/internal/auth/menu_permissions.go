package auth

import (
	_ "embed"
	"encoding/json"
)

//go:embed menu_permissions.json
var legacyMenuPermissionsJSON []byte

func LegacyMenuPermissions() (map[string]string, error) {
	permissions := make(map[string]string)
	if err := json.Unmarshal(legacyMenuPermissionsJSON, &permissions); err != nil {
		return nil, err
	}
	return permissions, nil
}
