package oaschedule

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	items       []Schedule
	filter      Filter
	created     Input
	deletedID   int64
	deletedUser int64
}

func (s *fakeStore) List(_ context.Context, _ int64, filter Filter) ([]Schedule, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Detail(_ context.Context, _ int64, id int64) (Schedule, error) {
	return Schedule{ID: id, Title: "整理报价"}, nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, input Input) (Schedule, error) {
	s.created = input
	return Schedule{ID: 5, Title: input.Title}, nil
}
func (s *fakeStore) Delete(_ context.Context, userID, id int64) error {
	s.deletedID, s.deletedUser = id, userID
	return nil
}

func TestScheduleRoutesLoadCreateViewAndDeleteForCurrentUser(t *testing.T) {
	store := &fakeStore{items: []Schedule{{ID: 4, Title: "整理报价", StartTime: "2026-07-28T09:00", EndTime: "2026-07-28T10:30", LaborTime: 1.5, LaborType: 1}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }), WithClock(func() time.Time { return time.Date(2026, 7, 29, 12, 0, 0, 0, time.Local) })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/oa/schedule/?keywords=%E6%8A%A5%E4%BB%B7&labor_type=1&date_from=2026-07-01", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "整理报价") || store.filter.Search != "报价" || store.filter.LaborType != 1 {
		t.Fatalf("unexpected list: %d %s %#v", listed.Code, listed.Body.String(), store.filter)
	}

	form := url.Values{"title": {"复核合同"}, "start_time": {"2026-07-29T09:00"}, "end_time": {"2026-07-29T10:00"}, "labor_type": {"2"}, "content": {"确认条款"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/oa/schedule/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Title != "复核合同" || store.created.LaborType != 2 || !strings.Contains(created.Body.String(), `"id":5`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	viewed := httptest.NewRecorder()
	mux.ServeHTTP(viewed, httptest.NewRequest(http.MethodGet, "/oa/schedule/view/4/", nil))
	if viewed.Code != http.StatusOK || !strings.Contains(viewed.Body.String(), "整理报价") {
		t.Fatalf("unexpected view: %d %s", viewed.Code, viewed.Body.String())
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/oa/schedule/delete/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || store.deletedUser != 9 {
		t.Fatalf("unexpected delete: %d id=%d user=%d", deleted.Code, store.deletedID, store.deletedUser)
	}
}

func TestScheduleRejectsFutureAndOvernightIntervals(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }), WithClock(func() time.Time { return time.Date(2026, 7, 29, 12, 0, 0, 0, time.Local) })).Register(mux)
	for _, values := range []url.Values{
		{"title": {"未来日程"}, "start_time": {"2026-07-29T13:00"}, "end_time": {"2026-07-29T14:00"}},
		{"title": {"跨日"}, "start_time": {"2026-07-28T23:00"}, "end_time": {"2026-07-29T01:00"}},
	} {
		recorder := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, "/oa/schedule/add/", strings.NewReader(values.Encode()))
		request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		mux.ServeHTTP(recorder, request)
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":1`) {
			t.Fatalf("expected validation failure: %d %s", recorder.Code, recorder.Body.String())
		}
	}
}

func TestCalendarBuildsDailyWorkHourSummary(t *testing.T) {
	store := &fakeStore{items: []Schedule{{ID: 1, Title: "会议", StartTime: "2026-07-28T09:00", EndTime: "2026-07-28T10:00", LaborTime: 1}, {ID: 2, Title: "方案", StartTime: "2026-07-28T14:00", EndTime: "2026-07-28T16:30", LaborTime: 2.5}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/oa/schedule/calendar/?start=2026-07-01&end=2026-07-31", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "当天总工时：3.5") || store.filter.DateFrom != "2026-07-01" || store.filter.DateTo != "2026-07-31" {
		t.Fatalf("unexpected calendar: %d %s %#v", recorder.Code, recorder.Body.String(), store.filter)
	}
}
