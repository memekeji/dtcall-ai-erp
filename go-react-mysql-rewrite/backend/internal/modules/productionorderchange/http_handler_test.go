package productionorderchange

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

func (s *handlerStore) List(context.Context) ([]Change, error) {
	return []Change{{ID: 8, Code: "POC-001", ProductionPlanID: 3, ChangeType: "quantity", Status: Pending}}, nil
}

func (s *handlerStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 8, nil
}

func (s *handlerStore) Transition(_ context.Context, _ int64, action string) error {
	s.action = action
	return nil
}

func TestHandlerSupportsProductionOrderChangeLifecycle(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/production/api/order-change/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "POC-001") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}

	body := `{"production_plan_id":3,"change_type":"quantity","change_reason":"客户追加","old_value":{"quantity":10},"new_value":{"quantity":20}}`
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/order-change/", strings.NewReader(body)))
	if recorder.Code != http.StatusOK || store.created.ProductionPlanID != 3 || store.created.NewValue["quantity"].(float64) != 20 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.created)
	}

	for _, action := range []string{"review", "execute"} {
		recorder = httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/order-change/8/"+action+"/", nil))
		if recorder.Code != http.StatusOK || store.action != action {
			t.Fatal(action, recorder.Code, recorder.Body.String(), store.action)
		}
	}
}

func TestHandlerRejectsInvalidProductionOrderChange(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/order-change/", strings.NewReader(`{"production_plan_id":3,"change_type":"quantity","change_reason":"","new_value":{}}`)))
	if recorder.Code != http.StatusBadRequest {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
}
