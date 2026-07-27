package config

import (
	"fmt"
	"os"
)

type Config struct {
	AppEnv        string
	AppHost       string
	AppPort       string
	MySQLHost     string
	MySQLPort     string
	MySQLDatabase string
	MySQLUser     string
	MySQLPassword string
}

func LoadFromEnv() Config {
	return Config{
		AppEnv:        env("APP_ENV", "development"),
		AppHost:       env("APP_HOST", "127.0.0.1"),
		AppPort:       env("APP_PORT", "8080"),
		MySQLHost:     env("MYSQL_HOST", "127.0.0.1"),
		MySQLPort:     env("MYSQL_PORT", "3306"),
		MySQLDatabase: env("MYSQL_DATABASE", "dtcall_rewrite"),
		MySQLUser:     env("MYSQL_USER", "dtcall"),
		MySQLPassword: env("MYSQL_PASSWORD", ""),
	}
}

func (c Config) HTTPAddr() string {
	return fmt.Sprintf("%s:%s", c.AppHost, c.AppPort)
}

func (c Config) MySQLDSN() string {
	return fmt.Sprintf("%s:%s@tcp(%s:%s)/%s?charset=utf8mb4&parseTime=true&loc=Local", c.MySQLUser, c.MySQLPassword, c.MySQLHost, c.MySQLPort, c.MySQLDatabase)
}

func env(key string, fallback string) string {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}
	return value
}
