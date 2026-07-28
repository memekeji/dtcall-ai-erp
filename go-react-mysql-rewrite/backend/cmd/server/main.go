package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"dtcall-rewrite/backend/internal/auth"
	"dtcall-rewrite/backend/internal/platform/config"
	"dtcall-rewrite/backend/internal/platform/db"
	"dtcall-rewrite/backend/internal/platform/httpserver"
	_ "github.com/go-sql-driver/mysql"
)

func main() {
	cfg := config.LoadFromEnv()
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	mysqlDB, err := db.OpenMySQL("mysql", cfg)
	if err != nil {
		logger.Error("failed to initialize mysql handle", "error", err)
		os.Exit(1)
	}
	defer mysqlDB.Close()

	credentialRepository := auth.NewMySQLCredentialRepositoryFromDB(mysqlDB)
	authService := auth.NewService(credentialRepository)

	server := &http.Server{
		Addr:              cfg.HTTPAddr(),
		Handler:           httpserver.NewRouter(cfg, httpserver.WithLoginSubmitHandler(auth.NewLoginSubmitHandler(authService))),
		ReadHeaderTimeout: 5 * time.Second,
	}

	go func() {
		logger.Info("starting dtcall rewrite backend", "addr", server.Addr)
		if err := server.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			logger.Error("server failed", "error", err)
			os.Exit(1)
		}
	}()

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, os.Interrupt, syscall.SIGTERM)
	<-stop

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := server.Shutdown(ctx); err != nil {
		logger.Error("server shutdown failed", "error", err)
		os.Exit(1)
	}
	logger.Info("server stopped")
}
