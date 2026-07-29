package inventoryitem

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	items   []Item
	created Input
	updated Input
	deleted int64
}

func (s *fakeStore) List(context.Context) ([]Item, error) { return s.items, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Item, error) {
	for _, v := range s.items {
		if v.ID == id {
			return v, nil
		}
	}
	return Item{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, v Input) (Item, error) {
	s.created = v
	return Item{ID: 8}, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, v Input) error { s.updated = v; return nil }
func (s *fakeStore) Delete(_ context.Context, id int64) error          { s.deleted = id; return nil }
func TestItemJSONCRUD(t *testing.T) {
	s := &fakeStore{items: []Item{{ID: 7, Name: "铝板", Code: "AL-01", CategoryName: "原材料", Unit: "张", Status: 1}}}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest("GET", "/inventory/api/item/", nil))
	if !strings.Contains(r.Body.String(), "铝板") {
		t.Fatal(r.Body.String())
	}
	b := `{"name":"钢板","code":"ST-01","category_id":2,"unit":"张","standard_cost":12.5,"status":1}`
	r = httptest.NewRecorder()
	m.ServeHTTP(r, jsonReq("POST", "/inventory/api/item/", b))
	if s.created.CategoryID != 2 || s.created.Unit != "张" {
		t.Fatal(s.created)
	}
}
func jsonReq(a, b, c string) *http.Request {
	r := httptest.NewRequest(a, b, strings.NewReader(c))
	r.Header.Set("Content-Type", "application/json")
	return r
}
