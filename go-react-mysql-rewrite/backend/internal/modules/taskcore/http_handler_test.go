package taskcore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	tasks             []Task
	workHours         []WorkHour
	taskFilter        TaskFilter
	workHourFilter    WorkHourFilter
	createdTask       TaskInput
	updatedTask       TaskInput
	deletedTaskID     int64
	createdWorkHour   WorkHourInput
	updatedWorkHour   WorkHourInput
	deletedWorkHourID int64
}

func (s *fakeStore) ListTasks(_ context.Context, _ int64, filter TaskFilter) ([]Task, int, error) {
	s.taskFilter = filter
	return s.tasks, len(s.tasks), nil
}
func (s *fakeStore) DetailTask(_ context.Context, _ int64, id int64) (Task, error) {
	for _, item := range s.tasks {
		if item.ID == id {
			return item, nil
		}
	}
	return Task{}, errNotFound
}
func (s *fakeStore) CreateTask(_ context.Context, _ int64, input TaskInput) (Task, error) {
	s.createdTask = input
	return Task{ID: 7, Title: input.Title}, nil
}
func (s *fakeStore) UpdateTask(_ context.Context, _ int64, _ int64, input TaskInput) error {
	s.updatedTask = input
	return nil
}
func (s *fakeStore) DeleteTask(_ context.Context, _ int64, id int64) error {
	s.deletedTaskID = id
	return nil
}
func (s *fakeStore) ListWorkHours(_ context.Context, _ int64, filter WorkHourFilter) ([]WorkHour, int, error) {
	s.workHourFilter = filter
	return s.workHours, len(s.workHours), nil
}
func (s *fakeStore) CreateWorkHour(_ context.Context, _ int64, input WorkHourInput) (WorkHour, error) {
	s.createdWorkHour = input
	return WorkHour{ID: 11, TaskID: input.TaskID}, nil
}
func (s *fakeStore) UpdateWorkHour(_ context.Context, _ int64, _ int64, input WorkHourInput) error {
	s.updatedWorkHour = input
	return nil
}
func (s *fakeStore) DeleteWorkHour(_ context.Context, _ int64, id int64) error {
	s.deletedWorkHourID = id
	return nil
}

func TestTaskRoutesListAndMutateCurrentUsersTasks(t *testing.T) {
	store := &fakeStore{tasks: []Task{{ID: 7, Title: "交付报价方案", Status: 2, Priority: 4, Progress: 35, ProjectName: "华东项目", AssigneeName: "张三"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/task/datalist/?status=2&priority=4&keywords=%E6%8A%A5%E4%BB%B7&page=2&limit=10", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "交付报价方案") || store.taskFilter.Status != 2 || store.taskFilter.Priority != 4 || store.taskFilter.Search != "报价" || store.taskFilter.Page != 2 || store.taskFilter.Limit != 10 {
		t.Fatalf("list: %d %s %#v", listed.Code, listed.Body.String(), store.taskFilter)
	}

	form := url.Values{"title": {"交付报价方案"}, "description": {"整理报价明细"}, "project_id": {"5"}, "assignee_id": {"12"}, "participant_ids": {"12,13"}, "start_date": {"2026-07-01"}, "end_date": {"2026-07-31"}, "estimated_hours": {"16"}, "priority": {"4"}, "status": {"2"}, "progress": {"35"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/task/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.createdTask.Title != "交付报价方案" || store.createdTask.ProjectID != 5 || len(store.createdTask.ParticipantIDs) != 2 || store.createdTask.EndDate != "2026-07-31" {
		t.Fatalf("create: %d %#v", created.Code, store.createdTask)
	}

	edited := httptest.NewRecorder()
	editRequest := httptest.NewRequest(http.MethodPost, "/task/7/edit/", strings.NewReader(form.Encode()))
	editRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, editRequest)
	if edited.Code != http.StatusOK || store.updatedTask.Progress != 35 {
		t.Fatalf("edit: %d %#v", edited.Code, store.updatedTask)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/task/7/delete/", nil))
	if deleted.Code != http.StatusOK || store.deletedTaskID != 7 {
		t.Fatalf("delete: %d id=%d", deleted.Code, store.deletedTaskID)
	}
}

func TestWorkHourRoutesListAndMutateRelatedTasks(t *testing.T) {
	store := &fakeStore{workHours: []WorkHour{{ID: 11, TaskID: 7, TaskTitle: "交付报价方案", UserName: "张三", WorkDate: "2026-07-28", Hours: 2.5}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/task/workhour/datalist/?task_id=7&user_id=9&start_date=2026-07-01&end_date=2026-07-31", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "交付报价方案") || store.workHourFilter.TaskID != 7 || store.workHourFilter.UserID != 9 {
		t.Fatalf("workhour list: %d %s %#v", listed.Code, listed.Body.String(), store.workHourFilter)
	}

	form := url.Values{"task_id": {"7"}, "user_id": {"9"}, "work_date": {"2026-07-28"}, "hours": {"2.5"}, "description": {"梳理报价明细"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/task/workhour/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.createdWorkHour.TaskID != 7 || store.createdWorkHour.Hours != 2.5 {
		t.Fatalf("workhour create: %d %#v", created.Code, store.createdWorkHour)
	}

	edited := httptest.NewRecorder()
	editRequest := httptest.NewRequest(http.MethodPost, "/task/workhour/11/edit/", strings.NewReader(form.Encode()))
	editRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, editRequest)
	if edited.Code != http.StatusOK || store.updatedWorkHour.Description != "梳理报价明细" {
		t.Fatalf("workhour edit: %d %#v", edited.Code, store.updatedWorkHour)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/task/workhour/11/delete/", nil))
	if deleted.Code != http.StatusOK || store.deletedWorkHourID != 11 {
		t.Fatalf("workhour delete: %d id=%d", deleted.Code, store.deletedWorkHourID)
	}
}
