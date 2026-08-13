package contractcore

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strconv"
	"strings"
	"testing"
)

type memoryBasicDataStore struct {
	nextID int64
	items  map[string]map[int64]BasicData
}

func (s *memoryBasicDataStore) List(context.Context, string) ([]Supplier, int, error) {
	return []Supplier{}, 0, nil
}
func (s *memoryBasicDataStore) Create(context.Context, Input) (Supplier, error) {
	return Supplier{}, nil
}
func (s *memoryBasicDataStore) Update(context.Context, int64, Input) error { return nil }
func (s *memoryBasicDataStore) Delete(context.Context, int64) error        { return nil }

func newMemoryBasicDataStore() *memoryBasicDataStore {
	return &memoryBasicDataStore{nextID: 1, items: map[string]map[int64]BasicData{}}
}

func (s *memoryBasicDataStore) ListBasicData(_ context.Context, kind, search string) ([]BasicData, int, error) {
	result := []BasicData{}
	for _, item := range s.items[kind] {
		if search == "" || strings.Contains(item.Name, search) || strings.Contains(item.Code, search) {
			result = append(result, item)
		}
	}
	return result, len(result), nil
}
func (s *memoryBasicDataStore) ChildrenBasicData(_ context.Context, kind string, parentID int64) ([]BasicData, error) {
	items, _, _ := s.ListBasicData(context.Background(), kind, "")
	result := []BasicData{}
	for _, item := range items {
		if item.ParentID == parentID && item.Active {
			result = append(result, item)
		}
	}
	return result, nil
}
func (s *memoryBasicDataStore) CreateBasicData(_ context.Context, kind string, in BasicDataInput) (BasicData, error) {
	if s.items[kind] == nil {
		s.items[kind] = map[int64]BasicData{}
	}
	item := BasicData{ID: s.nextID, Name: in.Name, Code: in.Code, ParentID: in.ParentID, CategoryID: in.CategoryID, SupplierID: in.SupplierID, Specification: in.Specification, Unit: in.Unit, Price: in.Price, Duration: in.Duration, Description: in.Description, Requirements: in.Requirements, TemplatePath: in.TemplatePath, SortOrder: in.SortOrder, Active: in.Active}
	s.nextID++
	s.items[kind][item.ID] = item
	return item, nil
}
func (s *memoryBasicDataStore) UpdateBasicData(_ context.Context, kind string, id int64, in BasicDataInput) error {
	item, ok := s.items[kind][id]
	if !ok {
		return ErrNotFound
	}
	item.Name, item.Code, item.ParentID, item.CategoryID, item.SupplierID = in.Name, in.Code, in.ParentID, in.CategoryID, in.SupplierID
	item.Specification, item.Unit, item.Price, item.Duration, item.Description, item.Requirements, item.TemplatePath, item.SortOrder, item.Active = in.Specification, in.Unit, in.Price, in.Duration, in.Description, in.Requirements, in.TemplatePath, in.SortOrder, in.Active
	s.items[kind][id] = item
	return nil
}
func (s *memoryBasicDataStore) DeleteBasicData(_ context.Context, kind string, id int64) error {
	if _, ok := s.items[kind][id]; !ok {
		return ErrNotFound
	}
	delete(s.items[kind], id)
	return nil
}

func basicRequest(t *testing.T, mux *http.ServeMux, method, path string, values url.Values) *httptest.ResponseRecorder {
	t.Helper()
	var body *strings.Reader
	if values != nil {
		body = strings.NewReader(values.Encode())
	} else {
		body = strings.NewReader("")
	}
	req := httptest.NewRequest(method, path, body)
	if values != nil {
		req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	}
	w := httptest.NewRecorder()
	mux.ServeHTTP(w, req)
	return w
}
func basicResponse(t *testing.T, w *httptest.ResponseRecorder) map[string]any {
	t.Helper()
	var response map[string]any
	if err := json.Unmarshal(w.Body.Bytes(), &response); err != nil {
		t.Fatal(err)
	}
	return response
}

func TestBasicDataRoutesCreateListEditAndDelete(t *testing.T) {
	store := newMemoryBasicDataStore()
	h := NewHandler(store)
	mux := http.NewServeMux()
	h.Register(mux)
	create := basicRequest(t, mux, http.MethodPost, "/contract/productcategory/add/", url.Values{"name": {"设备"}, "code": {"EQUIP"}, "sort_order": {"2"}, "is_active": {"true"}})
	if create.Code != http.StatusOK || basicResponse(t, create)["code"].(float64) != 0 {
		t.Fatalf("create=%s", create.Body.String())
	}
	list := basicRequest(t, mux, http.MethodGet, "/contract/productcategory/datalist/?search=%E8%AE%BE", nil)
	if data := basicResponse(t, list)["data"].([]any); len(data) != 1 {
		t.Fatalf("list=%s", list.Body.String())
	}
	edit := basicRequest(t, mux, http.MethodPost, "/contract/productcategory/edit/1/", url.Values{"name": {"办公设备"}, "code": {"EQUIP"}})
	if basicResponse(t, edit)["code"].(float64) != 0 {
		t.Fatalf("edit=%s", edit.Body.String())
	}
	deleted := basicRequest(t, mux, http.MethodPost, "/contract/product_category/delete/1/", nil)
	if basicResponse(t, deleted)["code"].(float64) != 0 {
		t.Fatalf("delete=%s", deleted.Body.String())
	}
}

func TestBasicDataSupportsProductServiceAndPurchaseItem(t *testing.T) {
	store := newMemoryBasicDataStore()
	h := NewHandler(store)
	mux := http.NewServeMux()
	h.Register(mux)
	for _, tc := range []struct {
		path   string
		values url.Values
	}{
		{"/contract/product/add/", url.Values{"name": {"测试产品"}, "code": {"P-1"}, "price": {"12.50"}}},
		{"/contract/services/add/", url.Values{"title": {"实施服务"}, "code": {"S-1"}, "price": {"8"}}},
		{"/contract/purchaseitem/add/", url.Values{"name": {"采购项"}, "code": {"I-1"}, "category_id": {"1"}, "reference_price": {"9.99"}}},
	} {
		w := basicRequest(t, mux, http.MethodPost, tc.path, tc.values)
		if basicResponse(t, w)["code"].(float64) != 0 {
			t.Fatalf("%s: %s", tc.path, w.Body.String())
		}
	}
	for _, path := range []string{"/contract/product/datalist/", "/contract/service/datalist/", "/contract/purchaseitem/datalist/"} {
		w := basicRequest(t, mux, http.MethodGet, path, nil)
		response := basicResponse(t, w)
		if response["code"].(float64) != 0 || int(response["count"].(float64)) != 1 {
			t.Fatalf("%s: %s", path, w.Body.String())
		}
	}
}

func TestBasicDataRejectsInvalidPrice(t *testing.T) {
	store := newMemoryBasicDataStore()
	h := NewHandler(store)
	mux := http.NewServeMux()
	h.Register(mux)
	w := basicRequest(t, mux, http.MethodPost, "/contract/services/add/", url.Values{"title": {"实施服务"}, "code": {"S-1"}, "price": {"-1"}})
	if response := basicResponse(t, w); response["code"].(float64) != 1 {
		t.Fatalf("response=%s", w.Body.String())
	}
}

var _ = strconv.Itoa
