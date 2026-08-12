package inventorystockout

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created, updated            Input
	checked, stocked, cancelled int64
}

func (s *fakeStore) List(context.Context, ListFilter) ([]Order, error) {
	return []Order{{ID: 8, Code: "OUT-001", StockOutType: "sale", WarehouseName: "主仓", TotalQuantity: 3, TotalAmount: 60, Status: 1}}, nil
}
func (s *fakeStore) Get(context.Context, int64) (Order, error) {
	return Order{ID: 8, Code: "OUT-001", Status: 1, Items: []Line{{ItemID: 5, ItemCode: "AL-01", ItemName: "铝板", Quantity: 3, UnitCost: 20, Amount: 60}}}, nil
}
func (s *fakeStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 8, nil
}
func (s *fakeStore) Update(_ context.Context, _ int64, input Input) error {
	s.updated = input
	return nil
}
func (s *fakeStore) Check(_ context.Context, id, _ int64) error  { s.checked = id; return nil }
func (s *fakeStore) Stock(_ context.Context, id, _ int64) error  { s.stocked = id; return nil }
func (s *fakeStore) Cancel(_ context.Context, id, _ int64) error { s.cancelled = id; return nil }

func TestHandlerSupportsStockOutLifecycle(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/inventory/api/stockout/?status=1", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), `"code":"OUT-001"`) {
		t.Fatal(listed.Code, listed.Body.String())
	}

	body := `{"code":"OUT-002","stock_out_type":"sale","warehouse_id":2,"customer_id":4,"remark":"发货","items":[{"item_id":5,"location_id":3,"batch_number":"B-1","quantity":3,"unit_cost":20}]}`
	created := httptest.NewRecorder()
	mux.ServeHTTP(created, jsonRequest(http.MethodPost, "/inventory/api/stockout/", body))
	if created.Code != http.StatusOK || store.created.WarehouseID != 2 || len(store.created.Items) != 1 || store.created.Items[0].Amount != 60 {
		t.Fatal(created.Code, created.Body.String(), store.created)
	}

	updated := httptest.NewRecorder()
	mux.ServeHTTP(updated, jsonRequest(http.MethodPut, "/inventory/api/stockout/8/", body))
	if updated.Code != http.StatusOK || store.updated.Code != "OUT-002" {
		t.Fatal(updated.Code, updated.Body.String(), store.updated)
	}

	checked := httptest.NewRecorder()
	mux.ServeHTTP(checked, httptest.NewRequest(http.MethodPost, "/inventory/api/stockout/8/check/", nil))
	stocked := httptest.NewRecorder()
	mux.ServeHTTP(stocked, httptest.NewRequest(http.MethodPost, "/inventory/api/stockout/8/stock/", nil))
	cancelled := httptest.NewRecorder()
	mux.ServeHTTP(cancelled, httptest.NewRequest(http.MethodPost, "/inventory/api/stockout/8/cancel/", nil))
	if store.checked != 8 || store.stocked != 8 || store.cancelled != 8 {
		t.Fatal(store.checked, store.stocked, store.cancelled)
	}
}

func TestHandlerRejectsInvalidStockOut(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, jsonRequest(http.MethodPost, "/inventory/api/stockout/", `{"stock_out_type":"sale","warehouse_id":2,"items":[{"item_id":5,"quantity":0}]}`))
	if !strings.Contains(recorder.Body.String(), "出库明细参数错误") {
		t.Fatal(recorder.Body.String())
	}
}

func jsonRequest(method, path, body string) *http.Request {
	return httptest.NewRequest(method, path, strings.NewReader(body))
}
