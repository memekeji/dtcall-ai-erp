package migration

import (
	"context"
	"database/sql"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

// Discover returns SQL migration filenames in deterministic full-name order.
// The filename, rather than the numeric prefix, is the identity so legacy
// duplicate numeric prefixes remain executable.
func Discover(dir string) ([]string, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	files := make([]string, 0, len(entries))
	for _, entry := range entries {
		if !entry.IsDir() && strings.HasSuffix(strings.ToLower(entry.Name()), ".sql") {
			files = append(files, entry.Name())
		}
	}
	sortMigrationFiles(files)
	return files, nil
}

// Apply executes every not-yet-recorded migration. Each file is recorded only
// after all of its statements succeed, making retries safe after a failed file.
func Apply(ctx context.Context, db *sql.DB, dir string) error {
	if db == nil {
		return errors.New("migration database is nil")
	}
	files, err := Discover(dir)
	if err != nil {
		return err
	}
	if _, err := db.ExecContext(ctx, `CREATE TABLE IF NOT EXISTS rewrite_schema_migrations (
		filename VARCHAR(255) NOT NULL PRIMARY KEY,
		applied_at DATETIME(6) NOT NULL
	) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4`); err != nil {
		return err
	}
	for _, filename := range files {
		var applied int
		err := db.QueryRowContext(ctx, "SELECT 1 FROM rewrite_schema_migrations WHERE filename=?", filename).Scan(&applied)
		if err == nil {
			continue
		}
		if !errors.Is(err, sql.ErrNoRows) {
			return err
		}
		contents, err := os.ReadFile(filepath.Join(dir, filename))
		if err != nil {
			return err
		}
		tx, err := db.BeginTx(ctx, nil)
		if err != nil {
			return err
		}
		failed := true
		defer func() {
			if failed {
				_ = tx.Rollback()
			}
		}()
		for _, statement := range splitSQLStatements(string(contents)) {
			if _, err = tx.ExecContext(ctx, statement); err != nil {
				_ = tx.Rollback()
				return err
			}
		}
		if _, err = tx.ExecContext(ctx, "INSERT INTO rewrite_schema_migrations(filename,applied_at) VALUES(?,?)", filename, time.Now()); err != nil {
			_ = tx.Rollback()
			return err
		}
		if err = tx.Commit(); err != nil {
			return err
		}
		failed = false
	}
	return nil
}

func sortMigrationFiles(files []string) { sort.Strings(files) }

func splitSQLStatements(sqlText string) []string {
	statements := []string{}
	start := 0
	quote := byte(0)
	for i := 0; i < len(sqlText); i++ {
		ch := sqlText[i]
		if quote != 0 {
			if ch == '\\' {
				i++
				continue
			}
			if ch == quote {
				quote = 0
			}
			continue
		}
		if ch == '\'' || ch == '"' || ch == '`' {
			quote = ch
			continue
		}
		if ch == '-' && i+1 < len(sqlText) && sqlText[i+1] == '-' {
			commentStart := i
			for i < len(sqlText) && sqlText[i] != '\n' {
				i++
			}
			if strings.TrimSpace(sqlText[start:commentStart]) == "" {
				start = i + 1
			}
			continue
		}
		if ch == '/' && i+1 < len(sqlText) && sqlText[i+1] == '*' {
			commentStart := i
			i += 2
			for i+1 < len(sqlText) && !(sqlText[i] == '*' && sqlText[i+1] == '/') {
				i++
			}
			i++
			if strings.TrimSpace(sqlText[start:commentStart]) == "" {
				start = i + 1
			}
			continue
		}
		if ch == ';' {
			if statement := strings.TrimSpace(sqlText[start:i]); statement != "" {
				statements = append(statements, statement)
			}
			start = i + 1
		}
	}
	if statement := strings.TrimSpace(sqlText[start:]); statement != "" {
		statements = append(statements, statement)
	}
	return statements
}
