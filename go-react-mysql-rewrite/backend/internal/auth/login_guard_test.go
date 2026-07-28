package auth

import (
	"context"
	"testing"
	"time"
)

type fakeLoginGuardStore struct {
	values map[string]int64
	keys   map[string]bool
	ttls   map[string]time.Duration
}

func newFakeLoginGuardStore() *fakeLoginGuardStore {
	return &fakeLoginGuardStore{
		values: make(map[string]int64),
		keys:   make(map[string]bool),
		ttls:   make(map[string]time.Duration),
	}
}

func (store *fakeLoginGuardStore) Exists(ctx context.Context, key string) (bool, error) {
	return store.keys[key], nil
}

func (store *fakeLoginGuardStore) TTL(ctx context.Context, key string) (time.Duration, error) {
	return store.ttls[key], nil
}

func (store *fakeLoginGuardStore) Increment(ctx context.Context, key string) (int64, error) {
	store.values[key]++
	store.keys[key] = true
	return store.values[key], nil
}

func (store *fakeLoginGuardStore) Expire(ctx context.Context, key string, ttl time.Duration) error {
	store.keys[key] = true
	store.ttls[key] = ttl
	return nil
}

func (store *fakeLoginGuardStore) Set(ctx context.Context, key string, ttl time.Duration) error {
	store.keys[key] = true
	store.ttls[key] = ttl
	return nil
}

func (store *fakeLoginGuardStore) Delete(ctx context.Context, keys ...string) error {
	for _, key := range keys {
		delete(store.values, key)
		delete(store.keys, key)
		delete(store.ttls, key)
	}
	return nil
}

func TestRedisLoginGuardLocksAccountAndIPAfterFiveFailedAttempts(t *testing.T) {
	ctx := context.Background()
	store := newFakeLoginGuardStore()
	guard := NewRedisLoginGuard(store)

	for attempt := 1; attempt <= 5; attempt++ {
		decision, err := guard.Record(ctx, "203.0.113.10", "admin", false)
		if err != nil {
			t.Fatalf("record failed attempt %d: %v", attempt, err)
		}
		if attempt < 5 && !decision.Allowed {
			t.Fatalf("attempt %d unexpectedly locked: %#v", attempt, decision)
		}
		if attempt == 5 && (decision.Allowed || decision.Message != "登录失败次数过多，请 15 分钟后再试") {
			t.Fatalf("fifth attempt must immediately return the old account-lock message, got %#v", decision)
		}
	}

	decision, err := guard.Check(ctx, "203.0.113.10", "admin")
	if err != nil {
		t.Fatalf("check account lock: %v", err)
	}
	if decision.Allowed || decision.Message != "登录失败次数过多，请 15 分钟后再试" {
		t.Fatalf("expected account lock, got %#v", decision)
	}
}

func TestRedisLoginGuardLocksIPAfterTwentyDistributedFailedAttempts(t *testing.T) {
	ctx := context.Background()
	store := newFakeLoginGuardStore()
	guard := NewRedisLoginGuard(store)

	for attempt := 1; attempt <= 20; attempt++ {
		username := "user-" + string(rune('a'+attempt))
		decision, err := guard.Record(ctx, "203.0.113.11", username, false)
		if err != nil {
			t.Fatalf("record failed attempt %d: %v", attempt, err)
		}
		if attempt < 20 && !decision.Allowed {
			t.Fatalf("attempt %d unexpectedly locked: %#v", attempt, decision)
		}
		if attempt == 20 && (decision.Allowed || decision.Message != "登录失败次数过多，请 30 分钟后再试") {
			t.Fatalf("twentieth distributed attempt must immediately return the old IP-lock message, got %#v", decision)
		}
	}
}

func TestRedisLoginGuardSuccessfulLoginOnlyClearsAccountAndIPAttemptPair(t *testing.T) {
	ctx := context.Background()
	store := newFakeLoginGuardStore()
	guard := NewRedisLoginGuard(store)

	if _, err := guard.Record(ctx, "203.0.113.12", "admin", false); err != nil {
		t.Fatalf("record failure: %v", err)
	}
	if _, err := guard.Record(ctx, "203.0.113.12", "admin", true); err != nil {
		t.Fatalf("record success: %v", err)
	}

	if store.keys["login_attempts:203.0.113.12:admin"] || store.keys["login_lock:203.0.113.12:admin"] {
		t.Fatalf("successful login must clear legacy account failure keys: %#v", store.keys)
	}
	if !store.keys["login_ip_attempts:203.0.113.12"] {
		t.Fatalf("old handler leaves the IP attempt window intact: %#v", store.keys)
	}
}
