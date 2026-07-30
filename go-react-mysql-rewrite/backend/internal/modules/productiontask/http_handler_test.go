package productiontask

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items []Task
	filter Filter
	userID, deletedID int64
	created, updated Input
	action string
	transitionID int64
	reason string
}

func (s *fakeStore) List(_ context.Context, filter Filter) ([]Task, int, error) { s.filter = filter; return s.items, len(s.items), nil }
func (s *fakeStore) Create(_ context.Context, userID int64, input Input) (Task, error) { s.userID, s.created = userID, input; return Task{ID: 5, Name: input.Name, Code: input.Code}, nil }
func (s *fakeStore) Update(_ context.Context, userID, id int64, input Input) error { s.userID, s.updated = userID, input; return nil }
func (s *fakeStore) Delete(_ context.Context, userID, id int64) error { s.userID, s.deletedID = userID, id; return nil }
func (s *fakeStore) Transition(_ context.Context, userID, id int64, action, reason string) error { s.userID, s.transitionID, s.action, s.reason = userID, id, action, reason; return nil }

func TestProductionTaskRoutesListMutateAndTransition(t *testing.T) {
	store := &fakeStore{items: []Task{{ID: 4, Name: "车架焊接", Code: "TASK-202607-001", PlanName: "七月交付计划", ProcedureName: "焊接", EquipmentName: "一号焊接机", AssigneeName: "张三", Quantity: "120.00", CompletedQuantity: "40.00", Status: 2, StatusDisplay: "进行中", CompletionRate: 33.33, PlanStartTime: "2026-07-29T08:00", PlanEndTime: "2026-07-29T18:00"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/production/task/execution/datalist/?search=%E7%84%8A%E6%8E%A5&status=2&assignee=9&equipment=3&page=2&limit=10", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "车架焊接") || !strings.Contains(listed.Body.String(), `"completion_rate":33.33`) || store.filter.Search != "焊接" || store.filter.Status != 2 || store.filter.AssigneeID != 9 || store.filter.EquipmentID != 3 || store.filter.Page != 2 || store.filter.Limit != 10 {
		t.Fatalf("unexpected list: %d %s %#v", listed.Code, listed.Body.String(), store.filter)
	}

	form := validTaskForm()
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/production/task/execution/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.PlanID != 2 || store.created.ProcedureID != 7 || store.created.EquipmentID != 3 || store.created.AssigneeID != 9 || store.created.Quantity != "120.00" || !strings.Contains(created.Body.String(), `"id":5`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/production/task/execution/edit/4/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.updated.Status != 2 || store.updated.Description != "焊接车架总成" {
		t.Fatalf("unexpected edit: %d %#v", edited.Code, store.updated)
	}

	started := httptest.NewRecorder()
	mux.ServeHTTP(started, httptest.NewRequest(http.MethodPost, "/production/task/execution/start/4/", nil))
	if started.Code != http.StatusOK || store.action != "start" || store.transitionID != 4 || !strings.Contains(started.Body.String(), "任务已开始") { t.Fatalf("unexpected start: %d %s", started.Code, started.Body.String()) }

	suspended := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/production/task/execution/suspend/4/", strings.NewReader("reason=%E7%AD%89%E5%BE%85%E6%9D%90%E6%96%99"))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(suspended, request)
	if suspended.Code != http.StatusOK || store.action != "suspend" || store.reason != "等待材料" || !strings.Contains(suspended.Body.String(), "任务已挂起") { t.Fatalf("unexpected suspend: %d %s", suspended.Code, suspended.Body.String()) }

	completed := httptest.NewRecorder()
	mux.ServeHTTP(completed, httptest.NewRequest(http.MethodPost, "/production/task/execution/complete/4/", nil))
	if completed.Code != http.StatusOK || store.action != "complete" || !strings.Contains(completed.Body.String(), "任务已完成") { t.Fatalf("unexpected complete: %d %s", completed.Code, completed.Body.String()) }

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/production/task/execution/delete/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), "生产任务删除成功") { t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String()) }
}

func TestProductionTaskRequiresLoginAndValidFields(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	unauthenticated := httptest.NewRecorder()
	mux.ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodGet, "/production/task/execution/datalist/", nil))
	if unauthenticated.Code != http.StatusOK || !strings.Contains(unauthenticated.Body.String(), `"code":401`) { t.Fatalf("unexpected unauthenticated response: %d %s", unauthenticated.Code, unauthenticated.Body.String()) }

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	invalid := httptest.NewRecorder()
	mux.ServeHTTP(invalid, httptest.NewRequest(http.MethodPost, "/production/task/execution/add/", nil))
	if invalid.Code != http.StatusOK || !strings.Contains(invalid.Body.String(), `"code":1`) || !strings.Contains(invalid.Body.String(), "请填写所有必填字段") { t.Fatalf("unexpected validation: %d %s", invalid.Code, invalid.Body.String()) }
}

func validTaskForm() url.Values { return url.Values{"plan_id": {"2"}, "name": {"车架焊接"}, "code": {"TASK-202607-001"}, "procedure_id": {"7"}, "equipment_id": {"3"}, "quantity": {"120.00"}, "plan_start_time": {"2026-07-29T08:00"}, "plan_end_time": {"2026-07-29T18:00"}, "status": {"2"}, "assignee_id": {"9"}, "description": {"焊接车架总成"}} }
