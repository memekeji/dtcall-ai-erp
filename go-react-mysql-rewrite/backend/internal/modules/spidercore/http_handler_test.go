package spidercore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct{ task Task }

func (s *fakeStore) List(context.Context) ([]Task, error) { return []Task{s.task}, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Task, error) {
	s.task.ID = id
	return s.task, nil
}
func (s *fakeStore) Create(_ context.Context, input TaskInput, actor int64) (Task, error) {
	return Task{ID: 2, Name: input.Name, TargetDescription: input.TargetDescription, TargetCount: input.TargetCount, Status: StatusDraft, CreatedByID: actor}, nil
}
func (s *fakeStore) Action(_ context.Context, id int64, action string, _ int64) (Task, error) {
	s.task.ID, s.task.Status = id, StatusQueued
	if action == "cancel" {
		s.task.Status = StatusCancelled
	}
	return s.task, nil
}

func TestHandlerServesSpiderTaskLifecycle(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{task: Task{ID: 1, Name: "华东企业", Status: StatusDraft}}).Register(mux)
	for _, item := range []struct{ method, path, body string }{
		{http.MethodGet, "/spider/api/tasks/", ""},
		{http.MethodPost, "/spider/api/tasks/", `{"name":"华东企业","target_description":"华东地区制造企业","target_count":50}`},
		{http.MethodPost, "/spider/api/tasks/1/action/", `{"action":"queue"}`},
		{http.MethodGet, "/spider/", ""},
	} {
		recorder := httptest.NewRecorder()
		request := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		request.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(recorder, request)
		if item.path == "/spider/" {
			if recorder.Code != http.StatusTemporaryRedirect || recorder.Header().Get("Location") != "/#spider" {
				t.Fatalf("redirect: %d %q", recorder.Code, recorder.Header().Get("Location"))
			}
			continue
		}
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s %s: %d %s", item.method, item.path, recorder.Code, recorder.Body.String())
		}
	}
}
