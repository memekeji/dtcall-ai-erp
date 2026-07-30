package config

import (
	"fmt"
	"os"
	"strconv"
)

type Config struct {
	AppEnv               string
	AppHost              string
	AppPort              string
	MySQLHost            string
	MySQLPort            string
	MySQLDatabase        string
	MySQLUser            string
	MySQLPassword        string
	RedisHost            string
	RedisPort            string
	RedisPassword        string
	RedisDB              int
	DjangoSecretKey      string
	SessionCookieSecure  bool
	MediaRoot            string
	MediaURL             string
	OnlyOfficeEnabled    bool
	OnlyOfficePublicPath string
}

func LoadFromEnv() Config {
	appEnv := env("APP_ENV", "development")
	return Config{
		AppEnv:               appEnv,
		AppHost:              env("APP_HOST", "127.0.0.1"),
		AppPort:              env("APP_PORT", "8080"),
		MySQLHost:            env("MYSQL_HOST", "127.0.0.1"),
		MySQLPort:            env("MYSQL_PORT", "3306"),
		MySQLDatabase:        env("MYSQL_DATABASE", "dtcall_rewrite"),
		MySQLUser:            env("MYSQL_USER", "dtcall"),
		MySQLPassword:        env("MYSQL_PASSWORD", ""),
		RedisHost:            env("REDIS_HOST", "127.0.0.1"),
		RedisPort:            env("REDIS_PORT", "6379"),
		RedisPassword:        env("REDIS_PASSWORD", ""),
		RedisDB:              envInt("REDIS_DB", 1),
		DjangoSecretKey:      env("DJANGO_SECRET_KEY", ""),
		SessionCookieSecure:  envBool("SESSION_COOKIE_SECURE", appEnv == "production"),
		MediaRoot:            env("MEDIA_ROOT", "media"),
		MediaURL:             env("MEDIA_URL", "/media/"),
		OnlyOfficeEnabled:    envBool("ONLYOFFICE_ENABLED", false),
		OnlyOfficePublicPath: env("ONLYOFFICE_PUBLIC_PATH", "/office/"),
	}
}

func (c Config) HTTPAddr() string {
	return fmt.Sprintf("%s:%s", c.AppHost, c.AppPort)
}

func (c Config) MySQLDSN() string {
	return fmt.Sprintf("%s:%s@tcp(%s:%s)/%s?charset=utf8mb4&parseTime=true&loc=Local", c.MySQLUser, c.MySQLPassword, c.MySQLHost, c.MySQLPort, c.MySQLDatabase)
}

func (c Config) RedisAddr() string {
	return fmt.Sprintf("%s:%s", c.RedisHost, c.RedisPort)
}

func env(key string, fallback string) string {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}
	return value
}

func envInt(key string, fallback int) int {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}
	parsed, err := strconv.Atoi(value)
	if err != nil {
		return fallback
	}
	return parsed
}

func envBool(key string, fallback bool) bool {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}
	parsed, err := strconv.ParseBool(value)
	if err != nil {
		return fallback
	}
	return parsed
}
