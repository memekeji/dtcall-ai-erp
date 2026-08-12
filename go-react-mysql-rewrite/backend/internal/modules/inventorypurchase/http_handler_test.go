package inventorypurchase

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created            Input
	reviewed, received []int64
}

func (s *fakeStore) List(context.Context, Filter) ([]Order, error) {
	return []Order{{ID: 8, Code: "PO-001", SupplierName: "供应商", Status: 1}}, nil
}
func (s *fakeStore) Get(context.Context, int64) (Order, error) {
	return Order{ID: 8, Code: "PO-001"}, nil
}
func (s *fakeStore) Create(_ context.Context, v Input) (int64, error) { s.created = v; return 8, nil }
func (s *fakeStore) Review(_ context.Context, id, _ int64) error      { s.reviewed = append(s.reviewed, id); return nil }
func (s *fakeStore) Receive(_ context.Context, id, _ int64) error     { s.received = append(s.received, id); return nil }
func TestHandlerSupportsPurchaseLifecycle(t *testing.T) {
	s := &fakeStore{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/inventory/api/purchase/", nil))
	if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), "PO-001") {
		t.Fatal(r.Code, r.Body.String())
	}
	body := `{"supplier_id":2,"warehouse_id":1,"items":[{"item_id":5,"quantity":3,"unit_price":20}]}`
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/inventory/api/purchase/", strings.NewReader(body)))
	if r.Code != http.StatusOK || s.created.Items[0].Amount != 60 {
		t.Fatal(r.Code, r.Body.String(), s.created)
	}
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/purchase/8/review/", nil))
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/purchase/8/check/", nil))
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/purchase/8/receive/", nil))
	if len(s.reviewed) != 2 || s.reviewed[0] != 8 || s.reviewed[1] != 8 || len(s.received) != 1 || s.received[0] != 8 {
		t.Fatal(s.reviewed, s.received)
	}
}
