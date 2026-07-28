package menu

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

type fakeStore struct {
	filter Filter
	items  []Menu
}

func (s *fakeStore) List(_ context.Context, filter Filter) ([]Menu, int64, error) {
	s.filter = filter
	return s.items, int64(len(s.items)), nil
}
func (s *fakeStore) Get(context.Context, int64) (Menu, error) { return s.items[0], nil }

func TestMenuListPreservesLegacyResponseAndFilters(t *testing.T) {
	store := &fakeStore{items: []Menu{{ID: 7, ParentID: 1, ModuleID: 2, Title: "员工管理", Src: "/user/employee/", Icon: "users", Sort: 3, Status: 1, CreatedAt: time.Date(2026, 1, 2, 3, 4, 5, 0, time.Local)}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/user/menu/?page=2&limit=10&keyword=%E5%91%98%E5%B7%A5&status=enabled", nil))
	if store.filter.Page != 2 || store.filter.Limit != 10 || store.filter.Keyword != "员工" || store.filter.Status == nil || *store.filter.Status != 1 {
		t.Fatalf("menu filters not preserved: %#v", store.filter)
	}
	var payload map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &payload)
	data := payload["data"].(map[string]any)
	item := data["items"].([]any)[0].(map[string]any)
	if payload["code"] != float64(200) || item["title"] != "员工管理" || item["create_time"] != "2026-01-02 03:04:05" {
		t.Fatalf("unexpected menu response: %#v", payload)
	}
}
