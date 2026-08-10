package migration

import (
	"strings"
	"testing"
)

func TestSplitSQLStatementsPreservesQuotedSemicolons(t *testing.T) {
	sql := "CREATE TABLE demo(id INT); INSERT INTO demo VALUES (1); INSERT INTO demo VALUES ('a;b'); -- ignored\n"
	statements := splitSQLStatements(sql)
	if len(statements) != 3 || !strings.Contains(statements[2], "'a;b'") {
		t.Fatalf("unexpected statements: %#v", statements)
	}
}

func TestMigrationFilesSortByFullFilename(t *testing.T) {
	files := []string{"000012_task.sql", "000012_customer.sql", "000003_base.sql"}
	sortMigrationFiles(files)
	want := []string{"000003_base.sql", "000012_customer.sql", "000012_task.sql"}
	for i := range want {
		if files[i] != want[i] {
			t.Fatalf("sorted files: %#v", files)
		}
	}
}
