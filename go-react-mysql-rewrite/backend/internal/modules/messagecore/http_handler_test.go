package messagecore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	items      []Message
	filter     Filter
	listedUser int64
	readUser   int64
	readID     int64
}

func (s *fakeStore) List(_ context.Context, userID int64, filter Filter) ([]Message, int, error) {
	s.listedUser, s.filter = userID, filter
	return s.items, len(s.items), nil
}

func (s *fakeStore) MarkRead(_ context.Context, userID, messageID int64) error {
	s.readUser, s.readID = userID, messageID
	return nil
}

func (s *fakeStore) UnreadCount(_ context.Context, _ int64) (int, error) { return 2, nil }

func TestCurrentUserCanListMessagesFilterAndMarkRead(t *testing.T) {
	store := &fakeStore{items: []Message{{ID: 12, Title: "审批已通过", CategoryType: "approval", IsRead: false, Category: &Category{ID: 4, Name: "审批通知", Code: "approval", Type: "approval"}, Sender: &Sender{ID: 2, Username: "manager", Name: "管理员"}}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/message/messages/?search=%E5%AE%A1%E6%89%B9&category_type=approval&is_read=false&is_starred=true", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "审批已通过") || !strings.Contains(listed.Body.String(), "\"count\":1") || !strings.Contains(listed.Body.String(), "\"category\":{\"id\":4") || !strings.Contains(listed.Body.String(), "\"sender\":{\"id\":2") {
		t.Fatalf("list response: %d %s", listed.Code, listed.Body.String())
	}
	if store.listedUser != 9 || store.filter.Search != "审批" || store.filter.CategoryType != "approval" || store.filter.IsRead == nil || *store.filter.IsRead || store.filter.IsStarred == nil || !*store.filter.IsStarred {
		t.Fatalf("unexpected list filter: user=%d filter=%#v", store.listedUser, store.filter)
	}

	marked := httptest.NewRecorder()
	mux.ServeHTTP(marked, httptest.NewRequest(http.MethodPost, "/message/messages/12/read/", nil))
	if marked.Code != http.StatusOK || store.readUser != 9 || store.readID != 12 || !strings.Contains(marked.Body.String(), "success") {
		t.Fatalf("read response: %d %s user=%d id=%d", marked.Code, marked.Body.String(), store.readUser, store.readID)
	}
}

func TestUnreadCountUsesCurrentUser(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/message/unread-count/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "\"unread_count\":2") {
		t.Fatalf("count response: %d %s", recorder.Code, recorder.Body.String())
	}
}
