package personaldashboard

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	userID int64
	today  time.Time
	data   Dashboard
}

func (s *fakeStore) Load(_ context.Context, userID int64, today time.Time) (Dashboard, error) {
	s.userID, s.today = userID, today
	return s.data, nil
}

func TestDashboardReturnsCurrentUsersSummary(t *testing.T) {
	store := &fakeStore{data: Dashboard{
		Stats: Stats{TotalTasks: 8, PendingTasks: 3, CompletedTasks: 4, TotalNotes: 6},
		TodayRecords: []WorkRecord{{ID: 1, Title: "客户访谈", StartTime: "09:00"}},
		PendingTasks: []Task{{ID: 2, Title: "完成报价", Priority: 4, Status: "todo"}},
		RecentNotes:  []Note{{ID: 3, Title: "会议要点", Category: "meeting", Important: true}},
	}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }), WithClock(func() time.Time {
		return time.Date(2026, time.July, 29, 12, 0, 0, 0, time.Local)
	})).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/personal/", nil))
	body := recorder.Body.String()
	if recorder.Code != http.StatusOK || !strings.Contains(body, "\"total_tasks\":8") || !strings.Contains(body, "客户访谈") || !strings.Contains(body, "完成报价") || !strings.Contains(body, "会议要点") {
		t.Fatalf("unexpected response: %d %s", recorder.Code, body)
	}
	if store.userID != 9 || store.today.Format("2006-01-02") != "2026-07-29" {
		t.Fatalf("unexpected load scope: user=%d date=%s", store.userID, store.today)
	}
}

func TestDashboardRequiresCurrentUser(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/personal/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "\"code\":401") {
		t.Fatalf("unexpected unauthenticated response: %d %s", recorder.Code, recorder.Body.String())
	}
}
