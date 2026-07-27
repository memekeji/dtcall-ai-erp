package db

import (
	"context"
	"database/sql"
	"time"
)

type MySQLConfig interface {
	MySQLDSN() string
}

func OpenMySQL(driverName string, cfg MySQLConfig) (*sql.DB, error) {
	conn, err := sql.Open(driverName, cfg.MySQLDSN())
	if err != nil {
		return nil, err
	}

	conn.SetConnMaxLifetime(10 * time.Minute)
	conn.SetMaxOpenConns(30)
	conn.SetMaxIdleConns(10)
	return conn, nil
}

func Ping(ctx context.Context, conn *sql.DB) error {
	pingCtx, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	return conn.PingContext(pingCtx)
}
