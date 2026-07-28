package auth

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestPermissionAuthorizerRequiresDjangoSessionAndLegacyPermission(t *testing.T) {
	manager := &fakeLegacySessionManager{session: LegacySession{AdminID: 7}}
	permissions := &fakePermissionCodeRepository{codes: []string{"user.add_position"}}
	authorizer := NewPermissionAuthorizer(manager, permissions)
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusNoContent) })

	unauthenticated := httptest.NewRecorder()
	authorizer.Require("user.add_position", next).ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodPost, "/position/add/", nil))
	if unauthenticated.Code != http.StatusUnauthorized {
		t.Fatalf("missing Django session must be rejected, got %d", unauthenticated.Code)
	}
	if unauthenticated.Header().Get("Content-Type") != "application/json; charset=utf-8" {
		t.Fatalf("unauthenticated legacy API response must be JSON, got %q", unauthenticated.Header().Get("Content-Type"))
	}

	allowedRequest := httptest.NewRequest(http.MethodPost, "/position/add/", nil)
	allowedRequest.AddCookie(&http.Cookie{Name: LegacySessionCookieName, Value: "session-123"})
	allowed := httptest.NewRecorder()
	authorizer.Require("user.add_position", next).ServeHTTP(allowed, allowedRequest)
	if allowed.Code != http.StatusNoContent || permissions.userID != 7 {
		t.Fatalf("granted legacy button permission must reach handler: status=%d user=%d", allowed.Code, permissions.userID)
	}

	denied := httptest.NewRecorder()
	authorizer.Require("user.delete_position", next).ServeHTTP(denied, allowedRequest)
	if denied.Code != http.StatusForbidden {
		t.Fatalf("missing legacy button permission must be forbidden, got %d", denied.Code)
	}
}

func TestPermissionAuthorizerProvidesVerifiedSessionToHandler(t *testing.T) {
	manager := &fakeLegacySessionManager{session: LegacySession{AdminID: 9, AdminUsername: "zhang"}}
	authorizer := NewPermissionAuthorizer(manager, &fakePermissionCodeRepository{codes: []string{"user.view_employee"}})
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		session, ok := SessionFromContext(r.Context())
		if !ok || session.AdminID != 9 || session.AdminUsername != "zhang" {
			t.Fatalf("verified session missing from request context: %#v", session)
		}
		w.WriteHeader(http.StatusNoContent)
	})
	request := httptest.NewRequest(http.MethodGet, "/user/admin/list/", nil)
	request.AddCookie(&http.Cookie{Name: LegacySessionCookieName, Value: "session-123"})
	response := httptest.NewRecorder()
	authorizer.Require("user.view_employee", next).ServeHTTP(response, request)
	if response.Code != http.StatusNoContent {
		t.Fatalf("unexpected status: %d", response.Code)
	}
}
