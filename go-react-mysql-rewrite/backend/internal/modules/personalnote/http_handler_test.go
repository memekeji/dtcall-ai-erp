package personalnote

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items                    []Note
	created                  NoteInput
	deletedID, deletedUserID int64
}

func (s *fakeStore) List(context.Context, int64, ListFilter) ([]Note, int, error) {
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, input NoteInput) (Note, error) {
	s.created = input
	return Note{ID: 5, Title: input.Title}, nil
}
func (s *fakeStore) Update(context.Context, int64, int64, NoteInput) error { return nil }
func (s *fakeStore) Delete(_ context.Context, userID, id int64) error {
	s.deletedID, s.deletedUserID = id, userID
	return nil
}

func TestLegacyNoteRoutesScopeRecordsToCurrentUser(t *testing.T) {
	store := &fakeStore{items: []Note{{ID: 3, Title: "客户访谈", Category: "work", Tags: "客户,回访", Important: true, Private: true}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/personal/note/?search=%E5%AE%A2%E6%88%B7&category=work", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "客户访谈") || !strings.Contains(response.Body.String(), "\"count\":1") {
		t.Fatalf("unexpected list response: %d %s", response.Code, response.Body.String())
	}
}

func TestLegacyNoteCreateAndDeleteRoutes(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	form := url.Values{"title": {"会议记录"}, "content": {"讨论迁移"}, "category": {"meeting"}, "tags": {"架构"}, "is_important": {"true"}, "is_private": {"false"}}
	create := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/personal/note/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(create, request)
	if create.Code != http.StatusOK || store.created.Title != "会议记录" || !store.created.Important || store.created.Private {
		t.Fatalf("unexpected create: %d %#v", create.Code, store.created)
	}
	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/personal/note/5/delete/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 5 || store.deletedUserID != 9 {
		t.Fatalf("unexpected delete: %d %d %d", deleted.Code, store.deletedID, store.deletedUserID)
	}
}
