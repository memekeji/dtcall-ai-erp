package serviceconfig

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	items []ServiceConfig
	saved ServiceConfig
}

func (s *fakeStore) List(context.Context) ([]ServiceConfig, error) { return s.items, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (ServiceConfig, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return ServiceConfig{}, errNotFound
}
func (s *fakeStore) Save(_ context.Context, item ServiceConfig) (ServiceConfig, error) {
	if item.ID == 0 {
		item.ID = 9
	}
	s.saved = item
	return item, nil
}
func (s *fakeStore) Delete(context.Context, int64) error { return nil }
func (s *fakeStore) SetEnabled(_ context.Context, id int64, enabled bool) (ServiceConfig, error) {
	s.saved = ServiceConfig{ID: id, Enabled: enabled, Status: statusFor(enabled)}
	return s.saved, nil
}
func (s *fakeStore) RecordTest(_ context.Context, id int64, status, lastError string) (ServiceConfig, error) {
	s.saved = ServiceConfig{ID: id, Status: status, LastError: lastError}
	return s.saved, nil
}

func TestProvidersReturnsLegacyOptions(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/system/service-config/providers/?category=ai", nil))
	if rr.Code != http.StatusOK || !strings.Contains(rr.Body.String(), "OpenAI") || !strings.Contains(rr.Body.String(), "智谱AI") {
		t.Fatalf("unexpected providers: %d %s", rr.Code, rr.Body.String())
	}
}

func TestSaveCreatesEnabledServiceConfiguration(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/service-config/add/", strings.NewReader("name=OpenAI&category=ai&provider=openai&api_key=key&is_enabled=true"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK || !store.saved.Enabled || store.saved.Status != "active" || store.saved.Provider != "openai" {
		t.Fatalf("unexpected save: status=%d item=%#v", rr.Code, store.saved)
	}
}

func TestTestSavedRejectsMissingAPIKeyAndRecordsError(t *testing.T) {
	store := &fakeStore{items: []ServiceConfig{{ID: 3, Name: "语音", Category: "tts", Provider: "aliyun"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodPost, "/system/service-config/3/test/", nil))
	if rr.Code != http.StatusBadRequest || store.saved.Status != "error" || store.saved.LastError != "API密钥未配置" {
		t.Fatalf("unexpected test result: %d %#v", rr.Code, store.saved)
	}
}
