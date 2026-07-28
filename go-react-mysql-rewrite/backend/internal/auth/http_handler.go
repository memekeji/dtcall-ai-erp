package auth

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
)

type Authenticator interface {
	Authenticate(ctx context.Context, username string, plainPassword string) (AuthenticateResult, error)
}

type CaptchaVerifier interface {
	Verify(ctx context.Context, value string, key string) bool
}

type LoginGuard interface {
	Check(ctx context.Context, clientIP string, username string) (LoginGuardDecision, error)
	Record(ctx context.Context, clientIP string, username string, authenticated bool) (LoginGuardDecision, error)
}

type LoginSubmitOption func(*loginSubmitOptions)

type loginSubmitOptions struct {
	captchaVerifier     CaptchaVerifier
	loginGuard          LoginGuard
	sessionIssuer       LegacySessionIssuer
	sessionCookieSecure bool
	auditLogger         LoginAuditLogger
}

func WithCaptchaVerifier(verifier CaptchaVerifier) LoginSubmitOption {
	return func(options *loginSubmitOptions) {
		options.captchaVerifier = verifier
	}
}

func WithLoginGuard(guard LoginGuard) LoginSubmitOption {
	return func(options *loginSubmitOptions) {
		options.loginGuard = guard
	}
}

func WithLegacySessionIssuer(issuer LegacySessionIssuer) LoginSubmitOption {
	return func(options *loginSubmitOptions) {
		options.sessionIssuer = issuer
	}
}

func WithLegacySessionCookieSecure(secure bool) LoginSubmitOption {
	return func(options *loginSubmitOptions) {
		options.sessionCookieSecure = secure
	}
}

func WithLoginAuditLogger(logger LoginAuditLogger) LoginSubmitOption {
	return func(options *loginSubmitOptions) {
		options.auditLogger = logger
	}
}

func NewLoginSubmitHandler(authenticator Authenticator, opts ...LoginSubmitOption) http.Handler {
	options := loginSubmitOptions{}
	for _, opt := range opts {
		opt(&options)
	}

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "请求方法错误"})
			return
		}

		if err := r.ParseForm(); err != nil {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "登录失败，请稍后重试"})
			return
		}

		username := strings.TrimSpace(r.FormValue("username"))
		plainPassword := r.FormValue("password")
		if username == "" || plainPassword == "" {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "用户名和密码不能为空"})
			return
		}

		if options.captchaVerifier != nil && !options.captchaVerifier.Verify(r.Context(), r.FormValue("captcha"), r.FormValue("captcha_key")) {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "验证码错误"})
			return
		}

		clientIP := clientIP(r)
		if options.loginGuard != nil {
			decision, err := options.loginGuard.Check(r.Context(), clientIP, username)
			if err != nil {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": "登录失败，请稍后重试"})
				return
			}
			if !decision.Allowed {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": decision.Message})
				return
			}
		}

		result, err := authenticator.Authenticate(r.Context(), username, plainPassword)
		if err != nil {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "登录失败，请稍后重试"})
			return
		}
		if options.loginGuard != nil {
			decision, err := options.loginGuard.Record(r.Context(), clientIP, username, result.Authenticated)
			if err != nil {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": "登录失败，请稍后重试"})
				return
			}
			if !decision.Allowed {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": decision.Message})
				return
			}
		}
		if !result.Authenticated {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "用户名或密码错误"})
			return
		}

		if options.sessionIssuer != nil {
			session, err := options.sessionIssuer.Issue(r.Context(), result)
			if err != nil {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": "登录失败，请稍后重试"})
				return
			}
			http.SetCookie(w, &http.Cookie{
				Name:     LegacySessionCookieName,
				Value:    session.ID,
				Path:     "/",
				MaxAge:   LegacySessionMaxAge,
				HttpOnly: true,
				Secure:   options.sessionCookieSecure,
				SameSite: http.SameSiteLaxMode,
			})
		}

		if options.auditLogger != nil {
			err := options.auditLogger.LogLogin(r.Context(), LoginAuditRecord{
				AdminID:   result.UserID,
				Username:  result.Username,
				Title:     "用户登录",
				Content:   "用户 " + result.Name + " 登录系统",
				IP:        clientIP,
				UserAgent: r.UserAgent(),
			})
			if err != nil {
				writeLegacyJSON(w, map[string]any{"code": 1, "msg": "登录失败，请稍后重试"})
				return
			}
		}

		writeLegacyJSON(w, map[string]any{
			"code": 0,
			"msg":  "登录成功",
			"data": map[string]any{
				"id":           result.UserID,
				"name":         result.Name,
				"username":     result.Username,
				"redirect_url": result.RedirectURL,
			},
		})
	})
}

func clientIP(r *http.Request) string {
	forwardedFor := r.Header.Get("X-Forwarded-For")
	if forwardedFor != "" {
		parts := strings.Split(forwardedFor, ",")
		return strings.TrimSpace(parts[0])
	}
	host := r.RemoteAddr
	if index := strings.LastIndex(host, ":"); index > -1 {
		return host[:index]
	}
	return host
}

func writeLegacyJSON(w http.ResponseWriter, payload map[string]any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(payload)
}
