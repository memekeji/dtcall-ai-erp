package productionmaterialrequest

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerStore struct {
	created Input
	action  string
}

func (s *handlerStore) List(context.Context) ([]Request, error) {
	return []Request{{ID: 8, Code: "REQ-001", ProductionPlanID: 3, ProductionPlanName: "门板生产", Status: Pending, StatusDisplay: "待审核"}}, nil
}
func (s *handlerStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 8, nil
}
func (s *handlerStore) Transition(_ context.Context, _ int64, action string) error {
	s.action = action
	return nil
}

func TestHandlerSupportsMaterialRequestLifecycle(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/production/api/material-request/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "REQ-001") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}

	body := `{"production_plan_id":3,"production_task_id":4,"request_date":"2026-07-30","description":"工单领料","items":[{"item_id":5,"request_quantity":2,"unit_cost":3.5,"remark":"板材"}]}`
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/material-request/", strings.NewReader(body)))
	if recorder.Code != http.StatusOK || store.created.ProductionPlanID != 3 || len(store.created.Items) != 1 || store.created.Items[0].Amount != 7 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.created)
	}

	for _, action := range []string{"review", "cancel"} {
		recorder = httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/material-request/8/"+action+"/", nil))
		if recorder.Code != http.StatusOK || store.action != action {
			t.Fatal(action, recorder.Code, recorder.Body.String(), store.action)
		}
	}
}

func TestHandlerRejectsMaterialRequestWithoutItems(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/material-request/", strings.NewReader(`{"production_plan_id":3,"items":[]}`)))
	if recorder.Code != http.StatusBadRequest {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
}
