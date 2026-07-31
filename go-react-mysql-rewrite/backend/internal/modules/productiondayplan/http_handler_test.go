package productiondayplan

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	created Input
	updated Input
	deleted int64
	action  string
	id      int64
}

func (s *fakeStore) List(context.Context, Filter) ([]DayPlan, int, error) {
	return []DayPlan{{ID: 4, Code: "DPL-001", Name: "车架日计划", Status: 1, StatusDisplay: "待审核", Quantity: "120.00"}}, 1, nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, v Input) (DayPlan, error) {
	s.created = v
	return DayPlan{ID: 5}, nil
}
func (s *fakeStore) Update(_ context.Context, _ int64, id int64, v Input) error {
	s.id, s.updated = id, v
	return nil
}
func (s *fakeStore) Delete(_ context.Context, _ int64, id int64) error { s.deleted = id; return nil }
func (s *fakeStore) Transition(_ context.Context, _ int64, id int64, action string) error {
	s.id, s.action = id, action
	return nil
}

func TestDayPlanCRUDAndLifecycle(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/production/line/dayplan/datalist/?search=%E8%BD%A6%E6%9E%B6", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "DPL-001") {
		t.Fatalf("unexpected list response: %d %s", listed.Code, listed.Body.String())
	}

	form := validDayPlanForm()
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/production/line/dayplan/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.ProductionPlanID != 2 || store.created.ManagerID != 9 || store.created.Quantity != "120.00" || store.created.Status != 1 {
		t.Fatalf("unexpected create: %d %#v", created.Code, store.created)
	}

	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/production/line/dayplan/edit/4/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.id != 4 || store.updated.ProductionLine != "一号生产线" {
		t.Fatalf("unexpected update: %d %#v", edited.Code, store.updated)
	}

	for _, action := range []string{"review", "start", "complete", "cancel"} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/line/dayplan/"+action+"/4/", nil))
		if recorder.Code != http.StatusOK || store.action != action || store.id != 4 {
			t.Fatalf("unexpected transition %s: %d %s", action, recorder.Code, recorder.Body.String())
		}
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/production/line/dayplan/delete/4/", nil))
	if deleted.Code != http.StatusOK || store.deleted != 4 || !strings.Contains(deleted.Body.String(), "生产线日计划删除成功") {
		t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String())
	}
}

func TestDayPlanRejectsInvalidFormAndUnauthenticatedRequest(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	unauthenticated := httptest.NewRecorder()
	mux.ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodGet, "/production/line/dayplan/datalist/", nil))
	if unauthenticated.Code != http.StatusOK || !strings.Contains(unauthenticated.Body.String(), `"code":401`) {
		t.Fatalf("unexpected unauthenticated response: %d %s", unauthenticated.Code, unauthenticated.Body.String())
	}

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	invalid := httptest.NewRecorder()
	mux.ServeHTTP(invalid, httptest.NewRequest(http.MethodPost, "/production/line/dayplan/add/", nil))
	if invalid.Code != http.StatusOK || !strings.Contains(invalid.Body.String(), "请填写所有必填字段") {
		t.Fatalf("unexpected validation: %d %s", invalid.Code, invalid.Body.String())
	}
}

func validDayPlanForm() url.Values {
	return url.Values{"name": {"车架日计划"}, "code": {"DPL-001"}, "production_line": {"一号生产线"}, "plan_date": {"2026-07-30"}, "production_plan_id": {"2"}, "quantity": {"120.00"}, "completed_quantity": {"0"}, "status": {"1"}, "manager_id": {"9"}, "description": {"车架装配日计划"}}
}
