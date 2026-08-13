package updatecore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct{ action string }

func (s *fakeStore) Info(context.Context) (Info, error) {
	return Info{CurrentVersion: "1.0.0", LatestVersion: "1.1.0", UpdateAvailable: true}, nil
}
func (s *fakeStore) Health(context.Context) (Health, error) {
	return Health{Status: "healthy", Version: "1.0.0", Commit: "abc123"}, nil
}
func (s *fakeStore) Act(_ context.Context, action string, _ ActionInput) (ActionResult, error) {
	s.action = action
	return ActionResult{Success: true}, nil
}

func TestHandlerSupportsVersionInfoHealthAndManagedActions(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for _, request := range []struct{ method, path, body, want string }{
		{http.MethodGet, "/system/version/info/", "", "1.1.0"},
		{http.MethodGet, "/system/version/health/", "", "healthy"},
		{http.MethodPost, "/system/version/update/", `{"target_version":"1.1.0"}`, "success"},
		{http.MethodPost, "/system/version/rollback/", "", "success"},
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(request.method, request.path, strings.NewReader(request.body)))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), request.want) {
			t.Fatal(request.path, response.Code, response.Body.String())
		}
	}
	if store.action != "rollback" {
		t.Fatal(store.action)
	}
}
