package auth

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeAuthenticator struct {
	result AuthenticateResult
	err    error
	calls  int
}

func (authenticator *fakeAuthenticator) Authenticate(ctx context.Context, username string, plainPassword string) (AuthenticateResult, error) {
	authenticator.calls++
	return authenticator.result, authenticator.err
}

type fakeCaptchaVerifier struct {
	ok bool
}

func (verifier fakeCaptchaVerifier) Verify(ctx context.Context, value string, key string) bool {
	return verifier.ok
}

type fakeLoginGuard struct {
	allowed           bool
	message           string
	recordedUsername  string
	recordedSucceeded bool
	recordCalls       int
}

func (guard *fakeLoginGuard) Check(ctx context.Context, clientIP string, username string) (LoginGuardDecision, error) {
	return LoginGuardDecision{Allowed: guard.allowed, Message: guard.message}, nil
}

func (guard *fakeLoginGuard) Record(ctx context.Context, clientIP string, username string, authenticated bool) (LoginGuardDecision, error) {
	guard.recordedUsername = username
	guard.recordedSucceeded = authenticated
	guard.recordCalls++
	return LoginGuardDecision{Allowed: true}, nil
}

func TestLoginSubmitHandlerHonorsLoginGuardLock(t *testing.T) {
	authenticator := &fakeAuthenticator{result: AuthenticateResult{Authenticated: true}}
	guard := &fakeLoginGuard{allowed: false, message: "登录失败次数过多，请 15 分钟后再试"}
	handler := NewLoginSubmitHandler(authenticator, WithLoginGuard(guard))

	response := postLogin(handler, url.Values{"username": {"admin"}, "password": {"secret-pass"}})
	payload := decodeResponse(t, response)

	if payload["code"] != float64(1) || payload["msg"] != "登录失败次数过多，请 15 分钟后再试" {
		t.Fatalf("unexpected guard payload: %#v", payload)
	}
	if authenticator.calls != 0 {
		t.Fatal("locked login attempt must not call authenticator")
	}
}

func TestLoginSubmitHandlerRecordsFailedAuthentication(t *testing.T) {
	authenticator := &fakeAuthenticator{result: AuthenticateResult{Authenticated: false}}
	guard := &fakeLoginGuard{allowed: true}
	handler := NewLoginSubmitHandler(authenticator, WithLoginGuard(guard))

	_ = postLogin(handler, url.Values{"username": {"admin"}, "password": {"wrong-pass"}})

	if guard.recordCalls != 1 || guard.recordedUsername != "admin" || guard.recordedSucceeded {
		t.Fatalf("expected failed attempt to be recorded, got %#v", guard)
	}
}

func TestLoginSubmitHandlerRejectsInvalidCaptcha(t *testing.T) {
	handler := NewLoginSubmitHandler(
		&fakeAuthenticator{result: AuthenticateResult{Authenticated: true}},
		WithCaptchaVerifier(fakeCaptchaVerifier{ok: false}),
	)

	response := postLogin(handler, url.Values{
		"username":    {"admin"},
		"password":    {"secret-pass"},
		"captcha":     {"bad"},
		"captcha_key": {"key"},
	})
	payload := decodeResponse(t, response)

	if payload["code"] != float64(1) || payload["msg"] != "验证码错误" {
		t.Fatalf("unexpected captcha payload: %#v", payload)
	}
}

func TestLoginSubmitHandlerReturnsLegacySuccessResponse(t *testing.T) {
	handler := NewLoginSubmitHandler(&fakeAuthenticator{
		result: AuthenticateResult{
			Authenticated: true,
			UserID:        7,
			Username:      "admin",
			Name:          "管理员",
			RedirectURL:   "/home/main/",
		},
	})

	response := postLogin(handler, url.Values{"username": {"admin"}, "password": {"secret-pass"}})
	payload := decodeResponse(t, response)

	if response.Code != http.StatusOK {
		t.Fatalf("expected status 200, got %d", response.Code)
	}
	if payload["code"] != float64(0) || payload["msg"] != "登录成功" {
		t.Fatalf("unexpected success payload: %#v", payload)
	}
	data := payload["data"].(map[string]any)
	if data["id"] != float64(7) || data["username"] != "admin" || data["name"] != "管理员" || data["redirect_url"] != "/home/main/" {
		t.Fatalf("unexpected success data: %#v", data)
	}
}

func TestLoginSubmitHandlerRejectsInvalidCredentials(t *testing.T) {
	handler := NewLoginSubmitHandler(&fakeAuthenticator{result: AuthenticateResult{Authenticated: false}})

	response := postLogin(handler, url.Values{"username": {"admin"}, "password": {"wrong-pass"}})
	payload := decodeResponse(t, response)

	if payload["code"] != float64(1) || payload["msg"] != "用户名或密码错误" {
		t.Fatalf("unexpected failure payload: %#v", payload)
	}
}

func TestLoginSubmitHandlerRequiresUsernameAndPassword(t *testing.T) {
	handler := NewLoginSubmitHandler(&fakeAuthenticator{})

	response := postLogin(handler, url.Values{"username": {""}, "password": {"secret-pass"}})
	payload := decodeResponse(t, response)

	if payload["code"] != float64(1) || payload["msg"] != "用户名和密码不能为空" {
		t.Fatalf("unexpected validation payload: %#v", payload)
	}
}

func TestLoginSubmitHandlerRejectsNonPostMethod(t *testing.T) {
	handler := NewLoginSubmitHandler(&fakeAuthenticator{})
	request := httptest.NewRequest(http.MethodGet, "/user/login-submit/", nil)
	response := httptest.NewRecorder()

	handler.ServeHTTP(response, request)
	payload := decodeResponse(t, response)

	if payload["code"] != float64(1) || payload["msg"] != "请求方法错误" {
		t.Fatalf("unexpected method payload: %#v", payload)
	}
}

func postLogin(handler http.Handler, form url.Values) *httptest.ResponseRecorder {
	request := httptest.NewRequest(http.MethodPost, "/user/login-submit/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	response := httptest.NewRecorder()
	handler.ServeHTTP(response, request)
	return response
}

func decodeResponse(t *testing.T, response *httptest.ResponseRecorder) map[string]any {
	t.Helper()
	var payload map[string]any
	if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode json: %v\nbody: %s", err, response.Body.String())
	}
	return payload
}
