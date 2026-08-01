package productionmaterialconfirmation

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerStore struct {
	confirmation ConfirmationInput
	consumption  ConsumptionInput
	updated      int64
	deleted      int64
}

func (s *handlerStore) ListConfirmations(context.Context) ([]Confirmation, error) {
	return []Confirmation{{ID: 3, ProductionPlanID: 8, MaterialIssueID: 11, ConfirmedQuantity: 4.5}}, nil
}
func (s *handlerStore) CreateConfirmation(_ context.Context, value ConfirmationInput) (int64, error) {
	s.confirmation = value
	return 3, nil
}
func (s *handlerStore) UpdateConfirmation(_ context.Context, id int64, value ConfirmationInput) error {
	s.updated, s.confirmation = id, value
	return nil
}
func (s *handlerStore) DeleteConfirmation(_ context.Context, id int64) error {
	s.deleted = id
	return nil
}
func (s *handlerStore) ListConsumptions(context.Context) ([]Consumption, error) {
	return []Consumption{{ID: 5, ProductionTaskID: 2, ResourceName: "电力", ConsumedQuantity: 6, Unit: "度"}}, nil
}
func (s *handlerStore) CreateConsumption(_ context.Context, value ConsumptionInput) (int64, error) {
	s.consumption = value
	return 5, nil
}
func (s *handlerStore) UpdateConsumption(_ context.Context, id int64, value ConsumptionInput) error {
	s.updated, s.consumption = id, value
	return nil
}
func (s *handlerStore) DeleteConsumption(_ context.Context, id int64) error {
	s.deleted = id
	return nil
}

func TestHandlerSupportsConfirmationAndConsumptionCRUD(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	for _, endpoint := range []string{"/production/api/order-material-confirmation/", "/production/api/resource-consumption/"} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, endpoint, nil))
		if recorder.Code != http.StatusOK {
			t.Fatal(endpoint, recorder.Code, recorder.Body.String())
		}
	}

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/order-material-confirmation/", strings.NewReader(`{"production_plan_id":8,"material_issue_id":11,"confirmed_quantity":4.5,"remarks":"已核对"}`)))
	if recorder.Code != http.StatusOK || store.confirmation.MaterialIssueID != 11 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.confirmation)
	}

	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/resource-consumption/", strings.NewReader(`{"production_task_id":2,"resource_type":"能源","resource_name":"电力","consumed_quantity":6,"unit":"度","cost":5.2,"consumption_time":"2026-08-01T10:30:00Z"}`)))
	if recorder.Code != http.StatusOK || store.consumption.ResourceName != "电力" {
		t.Fatal(recorder.Code, recorder.Body.String(), store.consumption)
	}

	for _, request := range []struct{ method, endpoint string }{{http.MethodPut, "/production/api/order-material-confirmation/3/"}, {http.MethodDelete, "/production/api/order-material-confirmation/3/"}, {http.MethodPut, "/production/api/resource-consumption/5/"}, {http.MethodDelete, "/production/api/resource-consumption/5/"}} {
		recorder = httptest.NewRecorder()
		body := strings.NewReader(`{"production_plan_id":8,"material_issue_id":11,"confirmed_quantity":1,"production_task_id":2,"resource_type":"人工","resource_name":"装配工时","consumed_quantity":1,"unit":"小时"}`)
		mux.ServeHTTP(recorder, httptest.NewRequest(request.method, request.endpoint, body))
		if recorder.Code != http.StatusOK {
			t.Fatal(request.method, request.endpoint, recorder.Code, recorder.Body.String())
		}
	}
}

func TestHandlerRejectsInvalidInputs(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerStore{}).Register(mux)
	for _, endpoint := range []string{"/production/api/order-material-confirmation/", "/production/api/resource-consumption/"} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, endpoint, strings.NewReader(`{}`)))
		if recorder.Code != http.StatusBadRequest {
			t.Fatal(endpoint, recorder.Code, recorder.Body.String())
		}
	}
}
