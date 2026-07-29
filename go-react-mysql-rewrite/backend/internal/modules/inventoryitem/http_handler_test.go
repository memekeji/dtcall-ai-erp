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
	if !strings.Contains(r.Body.String(), `"name":"铝板"`) {
		t.Fatal(r.Body.String())
	}
	b := `{"name":"钢板","code":"ST-01","category_id":2,"specification":"Q235 2mm","unit":"张","weight":1.25,"length":100,"width":50,"height":2,"volume":10000,"barcode":"6901234567890","qr_code":"QR-ST-01","standard_cost":12.5,"average_cost":12.75,"latest_cost":13.5,"retail_price":20,"wholesale_price":18,"min_stock":10,"max_stock":100,"reorder_point":20,"safety_stock":15,"shelf_life":365,"image":"/media/steel.jpg","description":"热轧钢板","status":1}`
	r = httptest.NewRecorder()
	m.ServeHTTP(r, jsonReq("POST", "/inventory/api/item/", b))
	if s.created.CategoryID != 2 || s.created.Unit != "张" || s.created.Specification != "Q235 2mm" || s.created.Weight != 1.25 || s.created.Length != 100 || s.created.Width != 50 || s.created.Height != 2 || s.created.Volume != 10000 || s.created.QRCode != "QR-ST-01" || s.created.AverageCost != 12.75 || s.created.LatestCost != 13.5 || s.created.RetailPrice != 20 || s.created.WholesalePrice != 18 || s.created.MinStock != 10 || s.created.MaxStock != 100 || s.created.ReorderPoint != 20 || s.created.SafetyStock != 15 || s.created.ShelfLife != 365 || s.created.Barcode != "6901234567890" || s.created.Image != "/media/steel.jpg" || s.created.Description != "热轧钢板" {
		t.Fatal(s.created)
	}
}
func jsonReq(a, b, c string) *http.Request {
	r := httptest.NewRequest(a, b, strings.NewReader(c))
	r.Header.Set("Content-Type", "application/json")
	return r
}
