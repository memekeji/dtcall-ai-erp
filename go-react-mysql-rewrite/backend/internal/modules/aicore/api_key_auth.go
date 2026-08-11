package aicore

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"strings"
	"sync"
	"time"
)

const apiKeyRateLimitWindow = time.Minute

type apiKeyRateLimiter struct {
	mu    sync.Mutex
	usage map[string][]time.Time
}

func newAPIKeyRateLimiter() *apiKeyRateLimiter {
	return &apiKeyRateLimiter{usage: make(map[string][]time.Time)}
}

func (l *apiKeyRateLimiter) allow(keyID string, limit int, now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	windowStart := now.Add(-apiKeyRateLimitWindow)
	usage := l.usage[keyID]
	kept := usage[:0]
	for _, usedAt := range usage {
		if usedAt.After(windowStart) {
			kept = append(kept, usedAt)
		}
	}
	if limit <= 0 || len(kept) >= limit {
		l.usage[keyID] = kept
		return false
	}
	l.usage[keyID] = append(kept, now)
	return true
}

func (h Handler) enhancedExecutionActor(w http.ResponseWriter, r *http.Request, workflowID string) (int64, bool) {
	authorization := strings.TrimSpace(r.Header.Get("Authorization"))
	if authorization == "" {
		if actor := h.actor(r); actor > 0 {
			return actor, true
		}
		apiKeyAuthError(w, http.StatusUnauthorized, "缺少登录态或API密钥")
		return 0, false
	}
	parts := strings.Fields(authorization)
	if len(parts) != 2 || !strings.EqualFold(parts[0], "Bearer") || !strings.HasPrefix(parts[1], "dk_") {
		apiKeyAuthError(w, http.StatusUnauthorized, "API密钥无效")
		return 0, false
	}
	store, ok := h.store.(APIKeyAuthenticator)
	if !ok {
		apiKeyAuthError(w, http.StatusUnauthorized, "API密钥认证不可用")
		return 0, false
	}
	hash := sha256.Sum256([]byte(parts[1]))
	key, err := store.FindAPIKeyByHash(r.Context(), hex.EncodeToString(hash[:]))
	if err != nil || !key.IsActive || (key.ExpiresAt != nil && !key.ExpiresAt.After(time.Now())) {
		apiKeyAuthError(w, http.StatusUnauthorized, "API密钥无效或已过期")
		return 0, false
	}
	if !apiKeyAllows(key.WorkflowIDs, workflowID) || !apiKeyAllows(key.Permissions, "execute") {
		apiKeyAuthError(w, http.StatusForbidden, "API密钥没有执行该工作流的权限")
		return 0, false
	}
	now := time.Now()
	if !h.apiKeyLimiter.allow(key.KeyID, key.RateLimit, now) {
		apiKeyAuthError(w, http.StatusTooManyRequests, "API密钥请求频率超限")
		return 0, false
	}
	if err := store.TouchAPIKey(r.Context(), key.KeyID, now); err != nil {
		apiKeyAuthError(w, http.StatusUnauthorized, "API密钥无效")
		return 0, false
	}
	return key.UserID, true
}

func apiKeyAllows(values []string, wanted string) bool {
	if len(values) == 0 {
		return true
	}
	for _, value := range values {
		value = strings.TrimSpace(value)
		if value == "*" || strings.EqualFold(value, wanted) {
			return true
		}
	}
	return false
}

func apiKeyAuthError(w http.ResponseWriter, status int, message string) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": status, "msg": message})
}
