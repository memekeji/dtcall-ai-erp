package productionreceipt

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

func (s *handlerStore) List(context.Context) ([]Receipt, error) {
	return []Receipt{{ID: 7, Code: "PRD-001", ProductionPlanID: 3, ReceiptQuantity: 8, Status: Pending, StatusDisplay: "待审核"}}, nil
}
func (s *handlerStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 7, nil
}
func (s *handlerStore) Transition(_ context.Context, _ int64, action string) error {
	s.action = action
	return nil
}

func TestHandlerSupportsProductReceiptLifecycle(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/production/api/product-receipt/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "PRD-001") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}

	body := `{"completion_report_id":9,"receipt_date":"2026-07-30","receipt_quantity":8,"storage_location":"成品库","remarks":"合格成品"}`
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/product-receipt/", strings.NewReader(body)))
	if recorder.Code != http.StatusOK || store.created.CompletionReportID != 9 || store.created.ReceiptQuantity != 8 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.created)
	}

	for _, action := range []string{"review", "execute", "cancel"} {
		recorder = httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/product-receipt/7/"+action+"/", nil))
		if recorder.Code != http.StatusOK || store.action != action {
			t.Fatal(action, recorder.Code, recorder.Body.String(), store.action)
		}
	}
}

func TestHandlerRejectsReceiptWithoutPlanOrCompletionReport(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/product-receipt/", strings.NewReader(`{"receipt_quantity":1}`)))
	if recorder.Code != http.StatusBadRequest {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
}
