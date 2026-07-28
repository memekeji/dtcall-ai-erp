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

type LoginSubmitOption func(*loginSubmitOptions)

type loginSubmitOptions struct {
	captchaVerifier CaptchaVerifier
}

func WithCaptchaVerifier(verifier CaptchaVerifier) LoginSubmitOption {
	return func(options *loginSubmitOptions) {
		options.captchaVerifier = verifier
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

		result, err := authenticator.Authenticate(r.Context(), username, plainPassword)
		if err != nil {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "登录失败，请稍后重试"})
			return
		}
		if !result.Authenticated {
			writeLegacyJSON(w, map[string]any{"code": 1, "msg": "用户名或密码错误"})
			return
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

func writeLegacyJSON(w http.ResponseWriter, payload map[string]any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(payload)
}
