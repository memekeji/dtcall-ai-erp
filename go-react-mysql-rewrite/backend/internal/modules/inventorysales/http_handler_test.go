package inventorysales

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created           Input
	reviewed, shipped int64
}

func (s *fakeStore) List(context.Context, Filter) ([]Order, error) {
	return []Order{{ID: 8, Code: "SO-001", CustomerName: "客户A", Status: 1}}, nil
}
func (s *fakeStore) Get(context.Context, int64) (Order, error) {
	return Order{ID: 8, Code: "SO-001"}, nil
}
func (s *fakeStore) Create(_ context.Context, v Input) (int64, error) { s.created = v; return 8, nil }
func (s *fakeStore) Review(_ context.Context, id, _ int64) error      { s.reviewed = id; return nil }
func (s *fakeStore) Ship(_ context.Context, id, _ int64) error        { s.shipped = id; return nil }
func TestHandlerSupportsSalesLifecycle(t *testing.T) {
	s := &fakeStore{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/inventory/api/sales/", nil))
	if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), "SO-001") {
		t.Fatal(r.Code, r.Body.String())
	}
	body := `{"customer_id":2,"warehouse_id":1,"items":[{"item_id":5,"quantity":3,"unit_price":20}]}`
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/inventory/api/sales/", strings.NewReader(body)))
	if r.Code != http.StatusOK || s.created.Items[0].Amount != 60 {
		t.Fatal(r.Code, r.Body.String(), s.created)
	}
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/sales/8/review/", nil))
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/inventory/api/sales/8/ship/", nil))
	if s.reviewed != 8 || s.shipped != 8 {
		t.Fatal(s.reviewed, s.shipped)
	}
}
