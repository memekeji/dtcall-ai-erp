package config

import "testing"

func TestLoadFromEnvBuildsRedisAddress(t *testing.T) {
	t.Setenv("REDIS_HOST", "redis.internal")
	t.Setenv("REDIS_PORT", "6380")
	t.Setenv("REDIS_PASSWORD", "redis-secret")
	t.Setenv("REDIS_DB", "1")
	t.Setenv("DJANGO_SECRET_KEY", "django-session-secret")
	t.Setenv("SESSION_COOKIE_SECURE", "true")

	config := LoadFromEnv()
	if config.RedisAddr() != "redis.internal:6380" {
		t.Fatalf("expected configured redis address, got %q", config.RedisAddr())
	}
	if config.RedisPassword != "redis-secret" || config.RedisDB != 1 || config.DjangoSecretKey != "django-session-secret" || !config.SessionCookieSecure {
		t.Fatalf("expected Django-compatible Redis configuration, got %#v", config)
	}
}
