package inventorystockin

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created, updated Input
	checked, stocked int64
}

func (s *fakeStore) List(context.Context, ListFilter) ([]Order, error) {
	return []Order{{ID: 8, Code: "IN-001", StockInType: "purchase", WarehouseName: "主仓", TotalQuantity: 3, TotalAmount: 60, Status: 1}}, nil
}
func (s *fakeStore) Get(context.Context, int64) (Order, error) {
	return Order{ID: 8, Code: "IN-001", Status: 1, Items: []Line{{ItemID: 5, ItemCode: "AL-01", ItemName: "铝板", Quantity: 3, UnitCost: 20, Amount: 60}}}, nil
}
func (s *fakeStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 8, nil
}
func (s *fakeStore) Update(_ context.Context, _ int64, input Input) error {
	s.updated = input
	return nil
}
func (s *fakeStore) Check(_ context.Context, id, _ int64) error { s.checked = id; return nil }
func (s *fakeStore) Stock(_ context.Context, id, _ int64) error { s.stocked = id; return nil }

func TestHandlerSupportsStockInLifecycle(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/inventory/api/stockin/?status=1", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), `"code":"IN-001"`) {
		t.Fatal(listed.Code, listed.Body.String())
	}

	body := `{"code":"IN-002","stock_in_type":"purchase","warehouse_id":2,"supplier_id":4,"remark":"到货","items":[{"item_id":5,"location_id":3,"batch_number":"B-1","quantity":3,"unit_cost":20}]}`
	created := httptest.NewRecorder()
	mux.ServeHTTP(created, jsonRequest(http.MethodPost, "/inventory/api/stockin/", body))
	if created.Code != http.StatusOK || store.created.WarehouseID != 2 || len(store.created.Items) != 1 || store.created.Items[0].Amount != 60 {
		t.Fatal(created.Code, created.Body.String(), store.created)
	}

	updated := httptest.NewRecorder()
	mux.ServeHTTP(updated, jsonRequest(http.MethodPut, "/inventory/api/stockin/8/", body))
	if updated.Code != http.StatusOK || store.updated.Code != "IN-002" {
		t.Fatal(updated.Code, updated.Body.String(), store.updated)
	}

	checked := httptest.NewRecorder()
	mux.ServeHTTP(checked, httptest.NewRequest(http.MethodPost, "/inventory/api/stockin/8/check/", nil))
	stocked := httptest.NewRecorder()
	mux.ServeHTTP(stocked, httptest.NewRequest(http.MethodPost, "/inventory/api/stockin/8/stock/", nil))
	if store.checked != 8 || store.stocked != 8 {
		t.Fatal(store.checked, store.stocked)
	}
}

func jsonRequest(method, path, body string) *http.Request {
	return httptest.NewRequest(method, path, strings.NewReader(body))
}
