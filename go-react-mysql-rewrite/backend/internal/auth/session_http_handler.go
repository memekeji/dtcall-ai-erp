package auth

import (
	"context"
	"errors"
	"net/http"
)

type LegacySessionManager interface {
	Read(ctx context.Context, sessionID string) (LegacySession, error)
	Delete(ctx context.Context, sessionID string) error
}

type PermissionCodeRepository interface {
	ListCodes(ctx context.Context, userID int64) ([]string, error)
}

type MenuRepository interface {
	List(ctx context.Context) ([]MenuNode, error)
}

type currentUserOptions struct {
	permissions PermissionCodeRepository
	menus       MenuRepository
	dataScope   DataScopeRepository
}

type CurrentUserOption func(*currentUserOptions)

func WithCurrentUserPermissions(repository PermissionCodeRepository) CurrentUserOption {
	return func(options *currentUserOptions) {
		options.permissions = repository
	}
}

func WithCurrentUserMenus(repository MenuRepository) CurrentUserOption {
	return func(options *currentUserOptions) {
		options.menus = repository
	}
}

func WithCurrentUserDataScope(repository DataScopeRepository) CurrentUserOption {
	return func(options *currentUserOptions) {
		options.dataScope = repository
	}
}

func NewCurrentUserHandler(manager LegacySessionManager, opts ...CurrentUserOption) http.Handler {
	options := currentUserOptions{}
	for _, opt := range opts {
		opt(&options)
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		cookie, err := r.Cookie(LegacySessionCookieName)
		if err != nil {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "未登录"})
			return
		}
		session, err := manager.Read(r.Context(), cookie.Value)
		if err != nil {
			message := "获取当前用户失败"
			if errors.Is(err, ErrInvalidLegacySession) {
				message = "未登录"
			}
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": message})
			return
		}
		data := map[string]any{"id": session.AdminID, "name": session.AdminName, "username": session.AdminUsername}
		codes := []string(nil)
		if options.permissions != nil {
			var err error
			codes, err = options.permissions.ListCodes(r.Context(), session.AdminID)
			if err != nil {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": "获取当前用户失败"})
				return
			}
			data["permissions"] = codes
		}
		if options.menus != nil {
			menus, err := options.menus.List(r.Context())
			if err != nil {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": "获取当前用户失败"})
				return
			}
			data["menus"] = FilterMenuTree(menus, NewPermissionSet(codes, false))
		}
		if options.dataScope != nil {
			scope, err := options.dataScope.Get(r.Context(), session.AdminID)
			if err != nil {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": "获取当前用户失败"})
				return
			}
			data["dataScope"] = scope
		}
		writeLegacyJSON(w, map[string]any{
			"code": 0,
			"msg":  "获取成功",
			"data": data,
		})
	})
}

func NewLogoutHandler(manager LegacySessionManager, auditLogger LoginAuditLogger, secureCookie bool) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		cookie, err := r.Cookie(LegacySessionCookieName)
		if err == nil && cookie.Value != "" {
			session, readErr := manager.Read(r.Context(), cookie.Value)
			if readErr == nil && auditLogger != nil {
				_ = auditLogger.LogLogin(r.Context(), LoginAuditRecord{
					AdminID: session.AdminID, Username: session.AdminUsername, Title: "用户登出",
					Content: "用户 " + session.AdminName + " 登出系统", IP: clientIP(r), UserAgent: r.UserAgent(),
				})
			}
			_ = manager.Delete(r.Context(), cookie.Value)
		}
		http.SetCookie(w, &http.Cookie{
			Name: LegacySessionCookieName, Value: "", Path: "/", MaxAge: -1,
			HttpOnly: true, Secure: secureCookie, SameSite: http.SameSiteLaxMode,
		})
		http.Redirect(w, r, "/user/login/", http.StatusFound)
	})
}
