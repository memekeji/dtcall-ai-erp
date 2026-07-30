package personaltask

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items     []Task
	created   Input
	toggledID int64
}

func (s *fakeStore) List(context.Context, int64, Filter) ([]Task, int, error) {
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, input Input) (Task, error) {
	s.created = input
	return Task{ID: 4, Title: input.Title}, nil
}
func (s *fakeStore) Update(context.Context, int64, int64, Input) error { return nil }
func (s *fakeStore) Delete(context.Context, int64, int64) error        { return nil }
func (s *fakeStore) Toggle(context.Context, int64, int64) (Task, error) {
	s.toggledID = 4
	return Task{ID: 4, Status: "completed", Progress: 100}, nil
}

func TestLegacyPersonalTaskListCreateAndToggle(t *testing.T) {
	store := &fakeStore{items: []Task{{ID: 4, Title: "整理周报", Priority: 3, Status: "todo", Progress: 0}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/personal/task/?status=todo", nil))
	if list.Code != 200 || !strings.Contains(list.Body.String(), "整理周报") {
		t.Fatalf("list: %d %s", list.Code, list.Body.String())
	}
	form := url.Values{"title": {"新任务"}, "priority": {"4"}, "status": {"todo"}, "progress": {"0"}}
	created := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/personal/task/add/", strings.NewReader(form.Encode()))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, req)
	if created.Code != 200 || store.created.Title != "新任务" {
		t.Fatalf("create: %d %#v", created.Code, store.created)
	}
	toggled := httptest.NewRecorder()
	mux.ServeHTTP(toggled, httptest.NewRequest(http.MethodPost, "/personal/task/4/toggle/", nil))
	if toggled.Code != 200 || store.toggledID != 4 || !strings.Contains(toggled.Body.String(), "completed") {
		t.Fatalf("toggle: %d %d %s", toggled.Code, store.toggledID, toggled.Body.String())
	}
}

func TestLegacyPersonalTaskPreservesScheduleAndHourFields(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	form := url.Values{"title": {"发布版本"}, "priority": {"4"}, "status": {"in_progress"}, "progress": {"40"}, "due_date": {"2026-07-31T18:00"}, "estimated_hours": {"6.5"}, "actual_hours": {"2"}}
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/personal/task/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.created.DueDate != "2026-07-31 18:00:00" || store.created.EstimatedHours == nil || *store.created.EstimatedHours != 6.5 || store.created.ActualHours == nil || *store.created.ActualHours != 2 {
		t.Fatalf("task fields were not preserved: %d %#v", response.Code, store.created)
	}
}
