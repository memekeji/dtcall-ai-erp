package personalnotice

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	items  []Notice
	filter Filter
}

func (s *fakeStore) List(_ context.Context, filter Filter) ([]Notice, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}

func TestListReturnsPublishedNoticesWithSearchAndTypeFilter(t *testing.T) {
	store := &fakeStore{items: []Notice{{ID: 3, Title: "系统升级通知", NoticeType: "system", Published: true}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/personal/notice/?search=%E5%8D%87%E7%BA%A7&notice_type=system", nil))

	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "系统升级通知") {
		t.Fatalf("list: %d %s", recorder.Code, recorder.Body.String())
	}
	if store.filter.Search != "升级" || store.filter.NoticeType != "system" || !store.filter.PublishedOnly {
		t.Fatalf("unexpected filter: %#v", store.filter)
	}
}

func TestNewsForcesCompanyNoticeType(t *testing.T) {
	store := &fakeStore{items: []Notice{{ID: 4, Title: "公司新闻", NoticeType: "company", Published: true}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/personal/news/?search=%E6%96%B0%E9%97%BB", nil))

	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "公司新闻") {
		t.Fatalf("news: %d %s", recorder.Code, recorder.Body.String())
	}
	if store.filter.Search != "新闻" || store.filter.NoticeType != "company" || !store.filter.PublishedOnly {
		t.Fatalf("unexpected filter: %#v", store.filter)
	}
}
