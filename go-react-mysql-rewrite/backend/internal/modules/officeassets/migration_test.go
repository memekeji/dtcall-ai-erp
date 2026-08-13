package officeassets

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAssetVehicleMigrationDefinesAllLegacyTables(t *testing.T) {
	path := filepath.Join("..", "..", "..", "..", "database", "migrations", "000102_admin_office_assets_vehicles.sql")
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	for _, table := range []string{"system_asset_category", "system_asset_brand", "system_asset", "system_asset_repair", "system_vehicle", "system_vehicle_maintenance", "system_vehicle_fee", "system_vehicle_oil"} {
		if !strings.Contains(string(data), "CREATE TABLE IF NOT EXISTS "+table) {
			t.Fatalf("missing table %s", table)
		}
	}
}
