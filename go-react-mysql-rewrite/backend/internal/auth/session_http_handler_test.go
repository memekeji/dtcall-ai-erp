package auth

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

type fakeLegacySessionManager struct {
	session   LegacySession
	readErr   error
	readID    string
	deletedID string
}

func (manager *fakeLegacySessionManager) Read(ctx context.Context, sessionID string) (LegacySession, error) {
	manager.readID = sessionID
	return manager.session, manager.readErr
}

func (manager *fakeLegacySessionManager) Delete(ctx context.Context, sessionID string) error {
	manager.deletedID = sessionID
	return nil
}

func TestCurrentUserHandlerReturnsDjangoSessionUser(t *testing.T) {
	manager := &fakeLegacySessionManager{session: LegacySession{ID: "session-123", AdminID: 7, AdminName: "管理员", AdminUsername: "admin"}}
	handler := NewCurrentUserHandler(manager)
	request := httptest.NewRequest(http.MethodGet, "/api/auth/current-user", nil)
	request.AddCookie(&http.Cookie{Name: LegacySessionCookieName, Value: "session-123"})
	response := httptest.NewRecorder()

	handler.ServeHTTP(response, request)

	if response.Code != http.StatusOK {
		t.Fatalf("expected current user success, got %d", response.Code)
	}
	var payload map[string]any
	if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode current user response: %v", err)
	}
	data := payload["data"].(map[string]any)
	if data["id"] != float64(7) || data["username"] != "admin" || data["name"] != "管理员" {
		t.Fatalf("unexpected current user response: %#v", payload)
	}
}

func TestLogoutHandlerClearsDjangoSessionAuditsAndRedirects(t *testing.T) {
	manager := &fakeLegacySessionManager{session: LegacySession{ID: "session-123", AdminID: 7, AdminName: "管理员", AdminUsername: "admin"}}
	auditLogger := &fakeLoginAuditLogger{}
	handler := NewLogoutHandler(manager, auditLogger, true)
	request := httptest.NewRequest(http.MethodGet, "/logout/", nil)
	request.AddCookie(&http.Cookie{Name: LegacySessionCookieName, Value: "session-123"})
	request.RemoteAddr = "198.51.100.9:49152"
	request.Header.Set("User-Agent", "dtcall-test-agent")
	response := httptest.NewRecorder()

	handler.ServeHTTP(response, request)

	if response.Code != http.StatusFound || response.Header().Get("Location") != "/user/login/" {
		t.Fatalf("expected legacy login redirect, status=%d location=%q", response.Code, response.Header().Get("Location"))
	}
	if manager.deletedID != "session-123" {
		t.Fatalf("expected Redis session deletion, got %q", manager.deletedID)
	}
	if auditLogger.record.Title != "用户登出" || auditLogger.record.Content != "用户 管理员 登出系统" || auditLogger.record.AdminID != 7 {
		t.Fatalf("unexpected logout audit: %#v", auditLogger.record)
	}
	cookies := response.Result().Cookies()
	if len(cookies) != 1 || cookies[0].Name != LegacySessionCookieName || cookies[0].MaxAge != -1 || !cookies[0].Secure {
		t.Fatalf("expected expired secure session cookie, got %#v", cookies)
	}
}
