package auth

import (
	"context"
	"encoding/json"
	"net/http"
)

type legacySessionContextKey struct{}

func SessionFromContext(ctx context.Context) (LegacySession, bool) {
	session, ok := ctx.Value(legacySessionContextKey{}).(LegacySession)
	return session, ok
}

type PermissionAuthorizer struct {
	sessions    LegacySessionManager
	permissions PermissionCodeRepository
}

func NewPermissionAuthorizer(sessions LegacySessionManager, permissions PermissionCodeRepository) PermissionAuthorizer {
	return PermissionAuthorizer{sessions: sessions, permissions: permissions}
}

func (authorizer PermissionAuthorizer) Require(permission string, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		cookie, err := r.Cookie(LegacySessionCookieName)
		if err != nil || cookie.Value == "" {
			writeUnauthorized(w)
			return
		}
		session, err := authorizer.sessions.Read(r.Context(), cookie.Value)
		if err != nil {
			writeUnauthorized(w)
			return
		}
		codes, err := authorizer.permissions.ListCodes(r.Context(), session.AdminID)
		if err != nil {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "权限检查失败"})
			return
		}
		if !NewPermissionSet(codes, false).Allows(permission) {
			http.Error(w, "您没有权限访问该页面", http.StatusForbidden)
			return
		}
		next.ServeHTTP(w, r.WithContext(context.WithValue(r.Context(), legacySessionContextKey{}, session)))
	})
}

func writeUnauthorized(w http.ResponseWriter) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(http.StatusUnauthorized)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": 401, "msg": "登录已过期，请重新登录", "data": map[string]any{"redirect_url": "/user/login/"}})
}
