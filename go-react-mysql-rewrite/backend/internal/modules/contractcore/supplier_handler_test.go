package contractcore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeSupplierStore struct {
	items            []Supplier
	search           string
	created, updated Input
	deleted          int64
}

func (s *fakeSupplierStore) List(_ context.Context, q string) ([]Supplier, int, error) {
	s.search = q
	return s.items, len(s.items), nil
}
func (s *fakeSupplierStore) Create(_ context.Context, v Input) (Supplier, error) {
	s.created = v
	return Supplier{ID: 6, Name: v.Name}, nil
}
func (s *fakeSupplierStore) Update(_ context.Context, id int64, v Input) error {
	s.updated = v
	return nil
}
func (s *fakeSupplierStore) Delete(_ context.Context, id int64) error { s.deleted = id; return nil }
func TestSupplierRoutes(t *testing.T) {
	s := &fakeSupplierStore{items: []Supplier{{ID: 4, Name: "华东物资", Code: "SUP-01", ContactPerson: "张工", Active: true}}}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest("GET", "/contract/supplier/datalist/?search=%E5%8D%8E%E4%B8%9C", nil))
	if r.Code != 200 || !strings.Contains(r.Body.String(), "华东物资") || s.search != "华东" {
		t.Fatal(r.Body.String())
	}
	f := url.Values{"name": {"华南物资"}, "code": {"SUP-02"}, "contact_person": {"李工"}, "contact_phone": {"13800000000"}, "is_active": {"false"}}
	r = httptest.NewRecorder()
	q := httptest.NewRequest("POST", "/contract/supplier/add/", strings.NewReader(f.Encode()))
	q.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	m.ServeHTTP(r, q)
	if r.Code != 200 || s.created.Code != "SUP-02" || s.created.Active {
		t.Fatal(r.Body.String())
	}
	r = httptest.NewRecorder()
	q = httptest.NewRequest("POST", "/contract/supplier/edit/4/", strings.NewReader(f.Encode()))
	q.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	m.ServeHTTP(r, q)
	if r.Code != 200 || s.updated.Name != "华南物资" {
		t.Fatal(r.Body.String())
	}
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest("POST", "/contract/supplier/delete/4/", nil))
	if r.Code != 200 || s.deleted != 4 {
		t.Fatal(r.Body.String())
	}
}
