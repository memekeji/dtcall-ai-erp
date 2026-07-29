package customercore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeSourceStore struct {
	items     []Source
	search    string
	created   SourceInput
	updated   SourceInput
	toggledID int64
	deletedID int64
}

func (s *fakeSourceStore) List(_ context.Context, search string) ([]Source, int, error) {
	s.search = search
	return s.items, len(s.items), nil
}
func (s *fakeSourceStore) Create(_ context.Context, input SourceInput) (Source, error) {
	s.created = input
	return Source{ID: 7, Title: input.Title}, nil
}
func (s *fakeSourceStore) Update(_ context.Context, _ int64, input SourceInput) error {
	s.updated = input
	return nil
}
func (s *fakeSourceStore) Toggle(_ context.Context, id int64) (Source, error) {
	s.toggledID = id
	return Source{ID: id, Status: 0}, nil
}
func (s *fakeSourceStore) Delete(_ context.Context, id int64) error { s.deletedID = id; return nil }

func TestCustomerSourceRoutesListAndMutate(t *testing.T) {
	store := &fakeSourceStore{items: []Source{{ID: 4, Title: "展会", Sort: 10, Status: 1, CreateTime: "2026-07-29 09:00:00"}}}
	mux := http.NewServeMux()
	NewSourceHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/customer/source/list/data/?search=%E5%B1%95", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "展会") || store.search != "展" {
		t.Fatalf("list: %d %s search=%q", listed.Code, listed.Body.String(), store.search)
	}

	form := url.Values{"title": {"官网咨询"}, "sort": {"20"}, "status": {"0"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/customer/source/form/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Title != "官网咨询" || store.created.Sort != 20 || store.created.Status != 0 {
		t.Fatalf("create: %d %#v", created.Code, store.created)
	}

	updated := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/customer/source/form/4/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(updated, request)
	if updated.Code != http.StatusOK || store.updated.Title != "官网咨询" {
		t.Fatalf("update: %d %#v", updated.Code, store.updated)
	}

	toggled := httptest.NewRecorder()
	mux.ServeHTTP(toggled, httptest.NewRequest(http.MethodPost, "/customer/source/toggle/4/", nil))
	if toggled.Code != http.StatusOK || store.toggledID != 4 || !strings.Contains(toggled.Body.String(), "客户来源已禁用") {
		t.Fatalf("toggle: %d %s id=%d", toggled.Code, toggled.Body.String(), store.toggledID)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/customer/source/delete/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), "删除成功") {
		t.Fatalf("delete: %d %s id=%d", deleted.Code, deleted.Body.String(), store.deletedID)
	}
}
