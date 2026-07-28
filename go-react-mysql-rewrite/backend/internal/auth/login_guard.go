package auth

import (
	"context"
	"fmt"
	"time"
)

const (
	loginAttemptTTL = 5 * time.Minute
	accountLockTTL  = 15 * time.Minute
	ipLockTTL       = 30 * time.Minute

	accountLockThreshold = 5
	ipLockThreshold      = 20
)

type LoginGuardDecision struct {
	Allowed bool
	Message string
}

type LoginGuardStore interface {
	Exists(ctx context.Context, key string) (bool, error)
	TTL(ctx context.Context, key string) (time.Duration, error)
	Increment(ctx context.Context, key string) (int64, error)
	Expire(ctx context.Context, key string, ttl time.Duration) error
	Set(ctx context.Context, key string, ttl time.Duration) error
	Delete(ctx context.Context, keys ...string) error
}

type RedisLoginGuard struct {
	store LoginGuardStore
}

func NewRedisLoginGuard(store LoginGuardStore) RedisLoginGuard {
	return RedisLoginGuard{store: store}
}

func (guard RedisLoginGuard) Check(ctx context.Context, clientIP string, username string) (LoginGuardDecision, error) {
	ipLocked, err := guard.store.Exists(ctx, ipLockKey(clientIP))
	if err != nil {
		return LoginGuardDecision{}, err
	}
	if ipLocked {
		return guard.lockDecision(ctx, ipLockKey(clientIP), 30)
	}

	accountLocked, err := guard.store.Exists(ctx, accountLockKey(clientIP, username))
	if err != nil {
		return LoginGuardDecision{}, err
	}
	if accountLocked {
		return guard.lockDecision(ctx, accountLockKey(clientIP, username), 15)
	}

	return LoginGuardDecision{Allowed: true}, nil
}

func (guard RedisLoginGuard) Record(ctx context.Context, clientIP string, username string, authenticated bool) (LoginGuardDecision, error) {
	if authenticated {
		if err := guard.store.Delete(ctx, accountAttemptsKey(clientIP, username), accountLockKey(clientIP, username)); err != nil {
			return LoginGuardDecision{}, err
		}
		return LoginGuardDecision{Allowed: true}, nil
	}

	attempts, err := guard.store.Increment(ctx, accountAttemptsKey(clientIP, username))
	if err != nil {
		return LoginGuardDecision{}, err
	}
	if err := guard.store.Expire(ctx, accountAttemptsKey(clientIP, username), loginAttemptTTL); err != nil {
		return LoginGuardDecision{}, err
	}

	ipAttempts, err := guard.store.Increment(ctx, ipAttemptsKey(clientIP))
	if err != nil {
		return LoginGuardDecision{}, err
	}
	if err := guard.store.Expire(ctx, ipAttemptsKey(clientIP), loginAttemptTTL); err != nil {
		return LoginGuardDecision{}, err
	}

	if attempts >= accountLockThreshold {
		if err := guard.store.Set(ctx, accountLockKey(clientIP, username), accountLockTTL); err != nil {
			return LoginGuardDecision{}, err
		}
		return lockDecisionForMinutes(15), nil
	}
	if ipAttempts >= ipLockThreshold {
		if err := guard.store.Set(ctx, ipLockKey(clientIP), ipLockTTL); err != nil {
			return LoginGuardDecision{}, err
		}
		return lockDecisionForMinutes(30), nil
	}

	return LoginGuardDecision{Allowed: true}, nil
}

func (guard RedisLoginGuard) lockDecision(ctx context.Context, key string, fallbackMinutes int) (LoginGuardDecision, error) {
	ttl, err := guard.store.TTL(ctx, key)
	if err != nil {
		return LoginGuardDecision{}, err
	}
	minutes := int(ttl / time.Minute)
	if minutes < 0 {
		minutes = fallbackMinutes
	}
	return lockDecisionForMinutes(minutes), nil
}

func lockDecisionForMinutes(minutes int) LoginGuardDecision {
	return LoginGuardDecision{
		Allowed: false,
		Message: fmt.Sprintf("登录失败次数过多，请 %d 分钟后再试", minutes),
	}
}

func accountAttemptsKey(clientIP string, username string) string {
	return fmt.Sprintf("login_attempts:%s:%s", clientIP, username)
}

func accountLockKey(clientIP string, username string) string {
	return fmt.Sprintf("login_lock:%s:%s", clientIP, username)
}

func ipAttemptsKey(clientIP string) string {
	return fmt.Sprintf("login_ip_attempts:%s", clientIP)
}

func ipLockKey(clientIP string) string {
	return fmt.Sprintf("login_ip_lock:%s", clientIP)
}
