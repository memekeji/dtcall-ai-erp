package workrecord

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items       []Record
	created     Input
	updated     Input
	deletedID   int64
	deletedUser int64
	filter      Filter
}

func (s *fakeStore) List(_ context.Context, _ int64, filter Filter) ([]Record, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, input Input) (Record, error) {
	s.created = input
	return Record{ID: 6, Title: input.Title}, nil
}
func (s *fakeStore) Update(_ context.Context, _ int64, _ int64, input Input) error {
	s.updated = input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, userID, id int64) error {
	s.deletedID, s.deletedUser = id, userID
	return nil
}

func TestLegacyWorkRecordRoutesUseCurrentUserScope(t *testing.T) {
	store := &fakeStore{items: []Record{{ID: 6, Title: "客户访谈", WorkType: "meeting", WorkDate: "2026-07-28", Duration: 1.5, Progress: 80, Difficulty: 3}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/personal/record/?search=%E5%AE%A2%E6%88%B7&work_type=meeting&date_from=2026-07-01", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "客户访谈") || !strings.Contains(listed.Body.String(), "\"count\":1") || !strings.Contains(listed.Body.String(), "\"work_type\":\"meeting\"") {
		t.Fatalf("unexpected list response: %d %s", listed.Code, listed.Body.String())
	}

	form := url.Values{"title": {"整理周报"}, "content": {"汇总本周事项"}, "work_type": {"daily"}, "work_date": {"2026-07-28"}, "start_time": {"09:00"}, "end_time": {"10:30"}, "duration": {"1.5"}, "progress": {"50"}, "difficulty": {"2"}, "result": {"初稿"}, "problem": {""}, "next_plan": {"复核"}}
	created := httptest.NewRecorder()
	createRequest := httptest.NewRequest(http.MethodPost, "/personal/record/add/", strings.NewReader(form.Encode()))
	createRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, createRequest)
	if created.Code != http.StatusOK || store.created.Title != "整理周报" || store.created.Duration != 1.5 {
		t.Fatalf("unexpected create response: %d %#v", created.Code, store.created)
	}

	edited := httptest.NewRecorder()
	editRequest := httptest.NewRequest(http.MethodPost, "/personal/record/6/edit/", strings.NewReader(form.Encode()))
	editRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, editRequest)
	if edited.Code != http.StatusOK || store.updated.Progress != 50 {
		t.Fatalf("unexpected edit response: %d %#v", edited.Code, store.updated)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/personal/record/6/delete/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 6 || store.deletedUser != 9 {
		t.Fatalf("unexpected delete response: %d id=%d user=%d", deleted.Code, store.deletedID, store.deletedUser)
	}
}

func TestWorkCalendarLimitsRecordsToRequestedMonth(t *testing.T) {
	store := &fakeStore{items: []Record{{ID: 6, Title: "客户访谈", WorkDate: "2026-07-28"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/personal/workcalendar/?year=2026&month=7", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "客户访谈") || store.filter.DateFrom != "2026-07-01" || store.filter.DateTo != "2026-07-31" {
		t.Fatalf("calendar: %d %s %#v", recorder.Code, recorder.Body.String(), store.filter)
	}
}
