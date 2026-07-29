package inventorylocation

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	items     []Location
	created   Input
	updated   Input
	deleted   int64
	deleteErr error
}

func (s *fakeStore) List(context.Context, int64) ([]Location, error) { return s.items, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Location, error) {
	for _, v := range s.items {
		if v.ID == id {
			return v, nil
		}
	}
	return Location{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, v Input) (Location, error) {
	s.created = v
	return Location{ID: 8}, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, v Input) error { s.updated = v; return nil }
func (s *fakeStore) Delete(_ context.Context, id int64) error          { s.deleted = id; return s.deleteErr }
func TestLegacyLocationJSONCRUD(t *testing.T) {
	s := &fakeStore{items: []Location{{ID: 7, WarehouseID: 3, WarehouseName: "上海仓", Name: "A区", Code: "A", LocationType: "area", Capacity: 10, Status: 1}}}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest("GET", "/inventory/api/location/?warehouse_id=3", nil))
	if r.Code != 200 || !strings.Contains(r.Body.String(), "区域") {
		t.Fatal(r.Body.String())
	}
	b := `{"warehouse_id":3,"name":"A-01","code":"A01","location_type":"bin","capacity":5,"status":1,"sort":2}`
	r = httptest.NewRecorder()
	m.ServeHTTP(r, jsonReq("POST", "/inventory/api/location/", b))
	if s.created.WarehouseID != 3 || s.created.LocationType != "bin" {
		t.Fatal(s.created)
	}
	r = httptest.NewRecorder()
	m.ServeHTTP(r, jsonReq("PUT", "/inventory/api/location/7/", b))
	if s.updated.Sort != 2 {
		t.Fatal(s.updated)
	}
}
func TestLocationDeleteProtectsChildren(t *testing.T) {
	s := &fakeStore{deleteErr: ErrHasChildren}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest("DELETE", "/inventory/api/location/7/", nil))
	if !strings.Contains(r.Body.String(), "子库位") {
		t.Fatal(r.Body.String())
	}
}
func jsonReq(method, path, body string) *http.Request {
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.Header.Set("Content-Type", "application/json")
	return r
}
