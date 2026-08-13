package adminoffice

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAdminOfficeMigrationDefinesLegacyWorkflowTables(t *testing.T) {
	contents, err := os.ReadFile(filepath.Join("..", "..", "..", "..", "database", "migrations", "000101_admin_office_workflows.sql"))
	if err != nil { t.Fatalf("行政办公迁移缺失: %v", err) }
	for _, table := range []string{"system_meeting_reservation", "system_seal", "system_seal_application", "system_document_category", "system_document"} {
		if !strings.Contains(string(contents), table) { t.Fatalf("迁移未定义 %s", table) }
	}
}
