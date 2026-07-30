package inventorystockcheck

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created   Input
	completed int64
}

func (s *fakeStore) List(context.Context, Filter) ([]Order, error) {
	return []Order{{ID: 8, Code: "CK-001", WarehouseName: "主仓", Status: 1}}, nil
}
func (s *fakeStore) Get(context.Context, int64) (Order, error) {
	return Order{ID: 8, Code: "CK-001"}, nil
}
func (s *fakeStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 8, nil
}
func (s *fakeStore) Complete(_ context.Context, id, _ int64) error { s.completed = id; return nil }
func TestHandlerCreatesAndCompletesStockCheck(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/inventory/api/check/", nil))
	if list.Code != http.StatusOK || !strings.Contains(list.Body.String(), "CK-001") {
		t.Fatal(list.Code, list.Body.String())
	}
	body := `{"warehouse_id":1,"check_type":"full","items":[{"item_id":5,"system_quantity":4,"actual_quantity":3,"unit_cost":20}]}`
	created := httptest.NewRecorder()
	mux.ServeHTTP(created, httptest.NewRequest(http.MethodPost, "/inventory/api/check/", strings.NewReader(body)))
	if created.Code != http.StatusOK || store.created.Items[0].Difference != -1 {
		t.Fatal(created.Code, created.Body.String(), store.created)
	}
	mux.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/check/8/complete/", nil))
	if store.completed != 8 {
		t.Fatal(store.completed)
	}
}
