package inventorywarehouse

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	items       []Warehouse
	created     Input
	updated     Input
	updatedID   int64
	deletedID   int64
	deleteError error
}

func (s *fakeStore) List(context.Context) ([]Warehouse, error) { return s.items, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Warehouse, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return Warehouse{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, input Input) (Warehouse, error) {
	s.created = input
	return Warehouse{ID: 8}, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, input Input) error {
	s.updatedID, s.updated = id, input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, id int64) error { s.deletedID = id; return s.deleteError }

func TestWarehouseRoutesPreserveLegacyJSONCRUD(t *testing.T) {
	store := &fakeStore{items: []Warehouse{{ID: 7, Name: "上海主仓", Code: "SH-MAIN", WarehouseType: "main", ManagerName: "张三", Capacity: 1000, UsedCapacity: 250, Status: 1, IsDefault: true}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/inventory/api/warehouse/", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "主仓库") || !strings.Contains(listed.Body.String(), `"usage_rate":25`) {
		t.Fatalf("list response: %d %s", listed.Code, listed.Body.String())
	}

	body := `{"name":"苏州分仓","code":"SZ-BRANCH","warehouse_type":"branch","address":"工业园区","manager_id":12,"phone":"0512","email":"warehouse@example.com","capacity":500,"status":1,"is_default":true,"remark":"备货仓"}`
	created := httptest.NewRecorder()
	mux.ServeHTTP(created, jsonRequest(http.MethodPost, "/inventory/api/warehouse/", body))
	if created.Code != http.StatusOK || store.created.Code != "SZ-BRANCH" || store.created.ManagerID != 12 || !store.created.IsDefault || !strings.Contains(created.Body.String(), "创建成功") {
		t.Fatalf("create response: %d %#v %s", created.Code, store.created, created.Body.String())
	}

	edited := httptest.NewRecorder()
	mux.ServeHTTP(edited, jsonRequest(http.MethodPut, "/inventory/api/warehouse/7/", body))
	if edited.Code != http.StatusOK || store.updatedID != 7 || store.updated.Capacity != 500 || !strings.Contains(edited.Body.String(), "更新成功") {
		t.Fatalf("update response: %d %d %#v %s", edited.Code, store.updatedID, store.updated, edited.Body.String())
	}
}

func TestWarehouseDeleteReportsInventoryProtection(t *testing.T) {
	store := &fakeStore{deleteError: ErrHasInventory}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodDelete, "/inventory/api/warehouse/7/", nil))
	if response.Code != http.StatusOK || store.deletedID != 7 || !strings.Contains(response.Body.String(), "库存记录") {
		t.Fatalf("delete response: %d id=%d %s", response.Code, store.deletedID, response.Body.String())
	}
}

func jsonRequest(method, path, body string) *http.Request {
	request := httptest.NewRequest(method, path, strings.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	return request
}
