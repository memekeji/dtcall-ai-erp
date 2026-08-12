package inventorytransfer

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created                      Input
	checked, executed, cancelled int64
}

func (s *fakeStore) List(context.Context, ListFilter) ([]Order, error) {
	return []Order{{ID: 8, Code: "TR-001", FromWarehouseName: "主仓", ToWarehouseName: "成品仓", Status: 1}}, nil
}
func (s *fakeStore) Get(context.Context, int64) (Order, error) {
	return Order{ID: 8, Code: "TR-001"}, nil
}
func (s *fakeStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 8, nil
}
func (s *fakeStore) Check(_ context.Context, id, _ int64) error   { s.checked = id; return nil }
func (s *fakeStore) Execute(_ context.Context, id, _ int64) error { s.executed = id; return nil }
func (s *fakeStore) Cancel(_ context.Context, id, _ int64) error  { s.cancelled = id; return nil }

func TestHandlerSupportsTransferLifecycle(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/inventory/api/transfer/", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "TR-001") {
		t.Fatal(listed.Code, listed.Body.String())
	}
	body := `{"from_warehouse_id":1,"to_warehouse_id":2,"items":[{"item_id":5,"quantity":3,"unit_cost":20}]}`
	created := httptest.NewRecorder()
	mux.ServeHTTP(created, httptest.NewRequest(http.MethodPost, "/inventory/api/transfer/", strings.NewReader(body)))
	if created.Code != http.StatusOK || store.created.FromWarehouseID != 1 || store.created.Items[0].Amount != 60 {
		t.Fatal(created.Code, created.Body.String(), store.created)
	}
	mux.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/transfer/8/check/", nil))
	mux.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/transfer/8/execute/", nil))
	mux.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/transfer/8/cancel/", nil))
	if store.checked != 8 || store.executed != 8 || store.cancelled != 8 {
		t.Fatal(store.checked, store.executed, store.cancelled)
	}
}
