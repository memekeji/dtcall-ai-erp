package main

import (
	"context"
	"database/sql"
	"log"
	"os"
	"path/filepath"

	_ "github.com/go-sql-driver/mysql"

	"dtcall-rewrite/backend/internal/platform/config"
	"dtcall-rewrite/backend/internal/platform/migration"
)

func main() {
	cfg := config.LoadFromEnv()
	db, err := sql.Open("mysql", cfg.MySQLDSN())
	if err != nil {
		log.Fatal(err)
	}
	defer db.Close()
	dir := os.Getenv("MIGRATIONS_DIR")
	if dir == "" {
		dir = filepath.Join("..", "database", "migrations")
	}
	if err := migration.Apply(context.Background(), db, dir); err != nil {
		log.Fatal(err)
	}
	log.Printf("database migrations applied from %s", dir)
}
