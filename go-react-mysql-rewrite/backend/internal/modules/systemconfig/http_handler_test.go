package systemconfig

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	configs []Config
	updated Config
}

func (s *fakeStore) List(context.Context) ([]Config, error) { return s.configs, nil }
func (s *fakeStore) Save(_ context.Context, input Input) (Config, error) {
	s.updated = Config{Key: input.Key, Value: input.Value, Description: input.Description, Active: input.Active}
	return s.updated, nil
}
func (s *fakeStore) UpdateValue(_ context.Context, key, value string) (Config, error) {
	s.updated = Config{Key: key, Value: value, Active: true}
	return s.updated, nil
}
func (s *fakeStore) SetActive(_ context.Context, key string, active bool) (Config, error) {
	s.updated = Config{Key: key, Active: active}
	return s.updated, nil
}

func TestConfigUpdateUsesChangePermission(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/config/update/", strings.NewReader("key=system_name&value=DTCall"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK || store.updated.Key != "system_name" || store.updated.Value != "DTCall" {
		t.Fatalf("unexpected update: status=%d config=%#v", rr.Code, store.updated)
	}
}
