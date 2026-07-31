package inventoryalert

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	filter  Filter
	handled int64
	scanned bool
}

func (s *fakeStore) List(_ context.Context, f Filter) ([]Alert, error) {
	s.filter = f
	return []Alert{{ID: 8, ItemCode: "AL-01", AlertType: "low_stock", Status: 1}}, nil
}
func (s *fakeStore) Handle(_ context.Context, id int64, _ int, _ int64) error {
	s.handled = id
	return nil
}
func (s *fakeStore) Scan(context.Context) (int, error) { s.scanned = true; return 2, nil }
func TestHandlerListsAndHandlesAlerts(t *testing.T) {
	s := &fakeStore{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/inventory/api/alert/?alert_type=low_stock&status=1", nil))
	if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), "AL-01") || s.filter.AlertType != "low_stock" {
		t.Fatal(r.Code, r.Body.String(), s.filter)
	}
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/inventory/api/alert/8/handle/", strings.NewReader(`{"status":2}`)))
	if r.Code != http.StatusOK || s.handled != 8 {
		t.Fatal(r.Code, r.Body.String(), s.handled)
	}
}
func TestHandlerScansInventoryAlerts(t *testing.T) {
	s := &fakeStore{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/inventory/api/alert/scan/run/", nil))
	if r.Code != http.StatusOK || !s.scanned || !strings.Contains(r.Body.String(), `"created":2`) {
		t.Fatal(r.Code, r.Body.String(), s.scanned)
	}
}
