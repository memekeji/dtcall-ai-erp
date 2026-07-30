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

type fakePermissionCodeRepository struct {
	codes  []string
	userID int64
}

type fakeMenuRepository struct{ menus []MenuNode }

func (repository fakeMenuRepository) List(ctx context.Context) ([]MenuNode, error) {
	return repository.menus, nil
}

type fakeDataScopeRepository struct{ scope DataScope }

func (repository fakeDataScopeRepository) Get(ctx context.Context, userID int64) (DataScope, error) {
	return repository.scope, nil
}

func (repository *fakePermissionCodeRepository) ListCodes(ctx context.Context, userID int64) ([]string, error) {
	repository.userID = userID
	return repository.codes, nil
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
	permissions := &fakePermissionCodeRepository{codes: []string{"customer.view_customer", "user.view_role"}}
	handler := NewCurrentUserHandler(
		manager,
		WithCurrentUserPermissions(permissions),
		WithCurrentUserMenus(fakeMenuRepository{menus: []MenuNode{{ID: 1, Title: "系统"}, {ID: 2, ParentID: 1, Title: "角色", Permission: "view_role"}}}),
		WithCurrentUserDataScope(fakeDataScopeRepository{scope: NewDataScope(UserAccessContext{UserID: 7, DepartmentID: 4})}),
	)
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
	codes := data["permissions"].([]any)
	if permissions.userID != 7 || len(codes) != 2 || codes[0] != "customer.view_customer" || codes[1] != "user.view_role" {
		t.Fatalf("unexpected current user permissions: %#v", data)
	}
	menus := data["menus"].([]any)
	if len(menus) != 1 {
		t.Fatalf("unexpected filtered menus: %#v", data)
	}
	scope := data["dataScope"].(map[string]any)
	if scope["scope"] != string(DataScopeSelfAndDepartment) || scope["departmentId"] != float64(4) || scope["canViewAll"] != false || scope["canViewDepartment"] != true {
		t.Fatalf("unexpected current user data scope: %#v", scope)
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
