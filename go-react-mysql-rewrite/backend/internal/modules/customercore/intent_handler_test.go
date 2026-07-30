package customercore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeIntentStore struct {
	items       []Intent
	search      string
	created     IntentInput
	updated     IntentInput
	toggledID   int64
	deletedID   int64
	updatedSort SortUpdate
	batch       []SortUpdate
}

func (s *fakeIntentStore) List(_ context.Context, search string) ([]Intent, int, error) {
	s.search = search
	return s.items, len(s.items), nil
}
func (s *fakeIntentStore) Create(_ context.Context, input IntentInput) (Intent, error) {
	s.created = input
	return Intent{ID: 9, Name: input.Name}, nil
}
func (s *fakeIntentStore) Update(_ context.Context, _ int64, input IntentInput) error {
	s.updated = input
	return nil
}
func (s *fakeIntentStore) Toggle(_ context.Context, id int64) (Intent, error) {
	s.toggledID = id
	return Intent{ID: id, Status: 0}, nil
}
func (s *fakeIntentStore) Delete(_ context.Context, id int64) error { s.deletedID = id; return nil }
func (s *fakeIntentStore) UpdateSort(_ context.Context, update SortUpdate) error {
	s.updatedSort = update
	return nil
}
func (s *fakeIntentStore) BatchUpdateSort(_ context.Context, updates []SortUpdate) error {
	s.batch = updates
	return nil
}

func TestCustomerIntentRoutesMutateAndUpdateSort(t *testing.T) {
	store := &fakeIntentStore{items: []Intent{{ID: 4, Name: "高意向", Sort: 1, Status: 1, CreateTime: "2026-07-29 09:00:00"}}}
	mux := http.NewServeMux()
	NewIntentHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/customer/intent/list/data/?search=%E6%84%8F%E5%90%91", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "高意向") || store.search != "意向" {
		t.Fatalf("list: %d %s", listed.Code, listed.Body.String())
	}

	form := url.Values{"name": {"低意向"}, "sort": {"20"}, "status": {"0"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/customer/intent/form/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Name != "低意向" || store.created.Sort != 20 {
		t.Fatalf("create: %d %#v", created.Code, store.created)
	}

	updated := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/customer/intent/form/4/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(updated, request)
	if updated.Code != http.StatusOK || store.updated.Name != "低意向" {
		t.Fatalf("update: %d %#v", updated.Code, store.updated)
	}

	toggled := httptest.NewRecorder()
	mux.ServeHTTP(toggled, httptest.NewRequest(http.MethodPost, "/customer/intent/toggle/4/", nil))
	if toggled.Code != http.StatusOK || store.toggledID != 4 || !strings.Contains(toggled.Body.String(), "客户意向已禁用") {
		t.Fatalf("toggle: %d %s", toggled.Code, toggled.Body.String())
	}

	sort := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/customer/intent/update-sort/4/", strings.NewReader(url.Values{"sort": {"7"}}.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(sort, request)
	if sort.Code != http.StatusOK || store.updatedSort != (SortUpdate{ID: 4, Sort: 7}) {
		t.Fatalf("sort: %d %#v", sort.Code, store.updatedSort)
	}

	batch := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/customer/intent/batch-update-sort/", strings.NewReader(`{"intents":[{"id":4,"sort":2},{"id":5,"sort":3}]}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(batch, request)
	if batch.Code != http.StatusOK || len(store.batch) != 2 || store.batch[1] != (SortUpdate{ID: 5, Sort: 3}) {
		t.Fatalf("batch: %d %#v", batch.Code, store.batch)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/customer/intent/delete/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), "删除成功") {
		t.Fatalf("delete: %d %s", deleted.Code, deleted.Body.String())
	}
}
