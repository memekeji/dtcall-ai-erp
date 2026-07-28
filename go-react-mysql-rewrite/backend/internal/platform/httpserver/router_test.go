package httpserver

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

type testConfig struct{}

func (testConfig) HTTPAddr() string { return "127.0.0.1:8080" }

func TestHealthEndpoint(t *testing.T) {
	router := NewRouter(testConfig{})
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodGet, "/healthz", nil)

	router.ServeHTTP(response, request)

	if response.Code != http.StatusOK {
		t.Fatalf("expected status 200, got %d", response.Code)
	}
}

func TestRouterMountsLegacyLoginSubmitHandler(t *testing.T) {
	router := NewRouter(
		testConfig{},
		WithLoginSubmitHandler(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.WriteHeader(http.StatusAccepted)
		})),
	)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/user/login-submit/", nil)

	router.ServeHTTP(response, request)

	if response.Code != http.StatusAccepted {
		t.Fatalf("expected injected login handler to run, got %d", response.Code)
	}
}

func TestModuleManifestEndpoint(t *testing.T) {
	router := NewRouter(testConfig{})
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodGet, "/api/modules", nil)

	router.ServeHTTP(response, request)

	if response.Code != http.StatusOK {
		t.Fatalf("expected status 200, got %d", response.Code)
	}

	var modules []map[string]any
	if err := json.Unmarshal(response.Body.Bytes(), &modules); err != nil {
		t.Fatalf("invalid json response: %v", err)
	}
	if len(modules) < 20 {
		t.Fatalf("expected migrated module manifest to cover major modules, got %d", len(modules))
	}
}
