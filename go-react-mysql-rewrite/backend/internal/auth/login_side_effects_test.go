package auth

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeLegacySessionIssuer struct {
	session  LegacySession
	err      error
	issuedTo AuthenticateResult
}

func (issuer *fakeLegacySessionIssuer) Issue(ctx context.Context, user AuthenticateResult) (LegacySession, error) {
	issuer.issuedTo = user
	return issuer.session, issuer.err
}

type fakeLoginAuditLogger struct {
	record LoginAuditRecord
	err    error
}

func (logger *fakeLoginAuditLogger) LogLogin(ctx context.Context, record LoginAuditRecord) error {
	logger.record = record
	return logger.err
}

func TestLoginSubmitHandlerIssuesLegacySessionAndWritesLoginAudit(t *testing.T) {
	sessionIssuer := &fakeLegacySessionIssuer{session: LegacySession{ID: "session-123"}}
	auditLogger := &fakeLoginAuditLogger{}
	handler := NewLoginSubmitHandler(
		&fakeAuthenticator{result: AuthenticateResult{
			Authenticated: true,
			UserID:        7,
			Username:      "admin",
			Name:          "管理员",
			RedirectURL:   "/home/main/",
		}},
		WithLegacySessionIssuer(sessionIssuer),
		WithLegacySessionCookieSecure(true),
		WithLoginAuditLogger(auditLogger),
	)

	form := url.Values{"username": {"admin"}, "password": {"secret-pass"}}
	request := httptest.NewRequest(http.MethodPost, "/user/login-submit/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	request.RemoteAddr = "198.51.100.9:49152"
	request.Header.Set("User-Agent", "dtcall-test-agent")
	response := postLoginRequest(handler, request)

	if response.Code != http.StatusOK {
		t.Fatalf("expected success response, got %d", response.Code)
	}
	cookies := response.Result().Cookies()
	if len(cookies) != 1 {
		t.Fatalf("expected exactly one session cookie, got %#v", cookies)
	}
	cookie := cookies[0]
	if cookie.Name != "sessionid" || cookie.Value != "session-123" || cookie.MaxAge != 7200 || !cookie.HttpOnly || !cookie.Secure || cookie.Path != "/" {
		t.Fatalf("unexpected legacy session cookie: %#v", cookie)
	}
	if sessionIssuer.issuedTo.UserID != 7 || sessionIssuer.issuedTo.Username != "admin" {
		t.Fatalf("unexpected session payload: %#v", sessionIssuer.issuedTo)
	}
	if auditLogger.record.AdminID != 7 || auditLogger.record.Username != "admin" || auditLogger.record.Title != "用户登录" || auditLogger.record.Content != "用户 管理员 登录系统" || auditLogger.record.IP != "198.51.100.9" || auditLogger.record.UserAgent != "dtcall-test-agent" {
		t.Fatalf("unexpected login audit: %#v", auditLogger.record)
	}
}

func postLoginRequest(handler http.Handler, request *http.Request) *httptest.ResponseRecorder {
	response := httptest.NewRecorder()
	handler.ServeHTTP(response, request)
	return response
}
