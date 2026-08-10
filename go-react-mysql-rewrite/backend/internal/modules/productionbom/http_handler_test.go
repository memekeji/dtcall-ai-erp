package productionbom

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type testStore struct{ created Input }

func (s *testStore) List(context.Context) ([]BOM, error) {
	return []BOM{{ID: 1, Code: "BOM-001", Name: "车架BOM", Status: 1}}, nil
}
func (s *testStore) Create(_ context.Context, v Input) (int64, error) { s.created = v; return 2, nil }
func (s *testStore) Update(context.Context, int64, Input) error       { return nil }
func (s *testStore) Delete(context.Context, int64) error              { return nil }
func (s *testStore) Copy(context.Context, int64) (int64, error)       { return 3, nil }
func TestHandlerCreatesBOMWithItems(t *testing.T) {
	s := &testStore{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/production/api/bom/", nil))
	if r.Code != 200 || !strings.Contains(r.Body.String(), "BOM-001") {
		t.Fatal(r.Code, r.Body.String())
	}
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/production/api/bom/", strings.NewReader(`{"name":"车架BOM","code":"BOM-002","items":[{"material_name":"钢管","material_code":"MAT-01","unit":"根","quantity":2}]}`)))
	if r.Code != 200 || len(s.created.Items) != 1 {
		t.Fatal(r.Code, r.Body.String(), s.created)
	}
}

func TestHandlerCopiesBOM(t *testing.T) {
	s := &testStore{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/production/api/bom/1/copy/", nil))
	if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), `"id":3`) {
		t.Fatal(r.Code, r.Body.String())
	}
}
