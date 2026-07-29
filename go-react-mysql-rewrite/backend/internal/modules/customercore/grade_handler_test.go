package customercore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeGradeStore struct {
	items     []Grade
	search    string
	created   GradeInput
	updated   GradeInput
	toggledID int64
	deletedID int64
}

func (s *fakeGradeStore) List(_ context.Context, search string) ([]Grade, int, error) {
	s.search = search
	return s.items, len(s.items), nil
}
func (s *fakeGradeStore) Create(_ context.Context, input GradeInput) (Grade, error) {
	s.created = input
	return Grade{ID: 8, Title: input.Title}, nil
}
func (s *fakeGradeStore) Update(_ context.Context, _ int64, input GradeInput) error {
	s.updated = input
	return nil
}
func (s *fakeGradeStore) Toggle(_ context.Context, id int64) (Grade, error) {
	s.toggledID = id
	return Grade{ID: id, Status: 0}, nil
}
func (s *fakeGradeStore) Delete(_ context.Context, id int64) error { s.deletedID = id; return nil }

func TestCustomerGradeRoutesListAndMutate(t *testing.T) {
	store := &fakeGradeStore{items: []Grade{{ID: 4, Title: "重点客户", Sort: 1, Status: 1, CreateTime: "2026-07-29 09:00:00"}}}
	mux := http.NewServeMux()
	NewGradeHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/customer/grade/list/data/?search=%E9%87%8D%E7%82%B9", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "重点客户") || store.search != "重点" {
		t.Fatalf("list: %d %s search=%q", listed.Code, listed.Body.String(), store.search)
	}

	form := url.Values{"title": {"普通客户"}, "sort": {"20"}, "status": {"0"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/customer/grade/form/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Title != "普通客户" || store.created.Sort != 20 || store.created.Status != 0 {
		t.Fatalf("create: %d %#v", created.Code, store.created)
	}

	updated := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/customer/grade/form/4/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(updated, request)
	if updated.Code != http.StatusOK || store.updated.Title != "普通客户" {
		t.Fatalf("update: %d %#v", updated.Code, store.updated)
	}

	toggled := httptest.NewRecorder()
	mux.ServeHTTP(toggled, httptest.NewRequest(http.MethodPost, "/customer/grade/toggle/4/", nil))
	if toggled.Code != http.StatusOK || store.toggledID != 4 || !strings.Contains(toggled.Body.String(), "客户等级已禁用") {
		t.Fatalf("toggle: %d %s id=%d", toggled.Code, toggled.Body.String(), store.toggledID)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/customer/grade/delete/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), "删除成功") {
		t.Fatalf("delete: %d %s id=%d", deleted.Code, deleted.Body.String(), store.deletedID)
	}
}
