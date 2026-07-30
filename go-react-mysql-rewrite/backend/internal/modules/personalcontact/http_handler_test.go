package personalcontact

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items       []Contact
	created     Input
	updated     Input
	deletedID   int64
	deletedUser int64
}

func (s *fakeStore) List(context.Context, int64, string) ([]Contact, int, error) {
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, input Input) (Contact, error) {
	s.created = input
	return Contact{ID: 8, Name: input.Name}, nil
}
func (s *fakeStore) Update(_ context.Context, _ int64, _ int64, input Input) error {
	s.updated = input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, userID, id int64) error {
	s.deletedID, s.deletedUser = id, userID
	return nil
}

func TestLegacyPersonalContactRoutesScopeRecordsToCurrentUser(t *testing.T) {
	store := &fakeStore{items: []Contact{{ID: 8, Name: "王丽", Company: "联络公司", Mobile: "13800000000", Important: true}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/personal/contact/?search=%E7%8E%8B", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "王丽") || !strings.Contains(listed.Body.String(), "\"count\":1") {
		t.Fatalf("unexpected list response: %d %s", listed.Code, listed.Body.String())
	}

	form := url.Values{"name": {"张敏"}, "company": {"客户公司"}, "email": {"zhang@example.com"}, "tags": {"客户,重点"}, "is_important": {"true"}}
	created := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/personal/contact/add/", strings.NewReader(form.Encode()))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, req)
	if created.Code != http.StatusOK || store.created.Name != "张敏" || !store.created.Important {
		t.Fatalf("unexpected create response: %d %#v", created.Code, store.created)
	}

	edited := httptest.NewRecorder()
	editRequest := httptest.NewRequest(http.MethodPost, "/personal/contact/8/edit/", strings.NewReader(form.Encode()))
	editRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, editRequest)
	if edited.Code != http.StatusOK || store.updated.Email != "zhang@example.com" {
		t.Fatalf("unexpected edit response: %d %#v", edited.Code, store.updated)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/personal/contact/8/delete/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 8 || store.deletedUser != 9 {
		t.Fatalf("unexpected delete response: %d id=%d user=%d", deleted.Code, store.deletedID, store.deletedUser)
	}
}
