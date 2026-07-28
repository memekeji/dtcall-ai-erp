package operationlog

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	filter Filter
	items  []Log
	item   Log
}

func (s *fakeStore) List(_ context.Context, filter Filter) ([]Log, int64, error) {
	s.filter = filter
	return s.items, int64(len(s.items)), nil
}
func (s *fakeStore) Get(context.Context, int64) (Log, error) { return s.item, nil }

func TestOperationLogListMapsFinalSchemaAndSanitizesDetails(t *testing.T) {
	store := &fakeStore{items: []Log{{ID: 7, Username: "admin", Action: "update", IP: "198.51.100.7", Details: "password=secret", CreatedAt: time.Date(2026, 1, 2, 3, 4, 5, 0, time.Local)}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/user/log/?page=2&limit=10&keyword=admin&action=update", nil))
	if store.filter.Page != 2 || store.filter.Limit != 10 || store.filter.Keyword != "admin" || store.filter.Action != "update" {
		t.Fatalf("filters not preserved: %#v", store.filter)
	}
	var payload map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &payload)
	item := payload["data"].(map[string]any)["items"].([]any)[0].(map[string]any)
	if payload["code"] != float64(200) || item["ip_address"] != "198.51.100.7" || item["user_agent"] != "" || item["created_at"] != "2026-01-02 03:04:05" {
		t.Fatalf("unexpected payload: %#v", payload)
	}
	if details := item["details"].(string); strings.Contains(details, "secret") || !strings.Contains(details, "*") {
		t.Fatalf("sensitive details were not sanitized: %q", details)
	}
}
