package inventorycategory

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	items       []Category
	created     Input
	updated     Input
	updatedID   int64
	deletedID   int64
	deleteError error
}

func (s *fakeStore) List(context.Context) ([]Category, error) { return s.items, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Category, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return Category{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, input Input) (Category, error) {
	s.created = input
	return Category{ID: 8, Name: input.Name}, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, input Input) error {
	s.updatedID, s.updated = id, input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, id int64) error {
	s.deletedID = id
	return s.deleteError
}

func TestCategoryRoutesPreserveLegacyJSONCRUD(t *testing.T) {
	store := &fakeStore{items: []Category{{ID: 7, Name: "金属材料", Code: "MAT", CategoryType: "material", ParentName: "原料", Status: 1, Sort: 10}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/inventory/api/category/", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "金属材料") || !strings.Contains(listed.Body.String(), "原材料") || !strings.Contains(listed.Body.String(), "status_display") {
		t.Fatalf("list response: %d %s", listed.Code, listed.Body.String())
	}

	body := `{"name":"铝板","code":"MAT-AL","category_type":"material","parent_id":7,"description":"板材","status":1,"sort":20}`
	created := httptest.NewRecorder()
	mux.ServeHTTP(created, jsonRequest(http.MethodPost, "/inventory/api/category/", body))
	if created.Code != http.StatusOK || store.created.Code != "MAT-AL" || store.created.ParentID != 7 || !strings.Contains(created.Body.String(), "创建成功") {
		t.Fatalf("create response: %d %#v %s", created.Code, store.created, created.Body.String())
	}

	edited := httptest.NewRecorder()
	updateBody := `{"name":"铝板","code":"MAT-AL","category_type":"material","description":"板材","status":1,"sort":20}`
	mux.ServeHTTP(edited, jsonRequest(http.MethodPut, "/inventory/api/category/7/", updateBody))
	if edited.Code != http.StatusOK || store.updatedID != 7 || store.updated.Sort != 20 || !strings.Contains(edited.Body.String(), "更新成功") {
		t.Fatalf("update response: %d id=%d %#v %s", edited.Code, store.updatedID, store.updated, edited.Body.String())
	}

	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/inventory/api/category/7/", nil))
	if detail.Code != http.StatusOK || !strings.Contains(detail.Body.String(), `"category_type":"material"`) {
		t.Fatalf("detail response: %d %s", detail.Code, detail.Body.String())
	}
}

func TestCategoryDeleteReportsRelationProtection(t *testing.T) {
	store := &fakeStore{deleteError: ErrHasChildren}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodDelete, "/inventory/api/category/7/", nil))
	if response.Code != http.StatusOK || store.deletedID != 7 || !strings.Contains(response.Body.String(), "子类别") {
		t.Fatalf("delete response: %d id=%d %s", response.Code, store.deletedID, response.Body.String())
	}
}

func jsonRequest(method, path, body string) *http.Request {
	request := httptest.NewRequest(method, path, strings.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	return request
}
