package position

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	positions []Position
	filter    ListFilter
	created   PositionInput
	updated   PositionInput
	updatedID int64
	deletedID int64
	statusID  int64
	status    int
}

func (store *fakeStore) List(ctx context.Context, filter ListFilter) ([]Position, int64, error) {
	store.filter = filter
	return store.positions, int64(len(store.positions)), nil
}

func (store *fakeStore) Get(ctx context.Context, id int64) (Position, error) {
	for _, item := range store.positions {
		if item.ID == id {
			return item, nil
		}
	}
	return Position{}, ErrNotFound
}

func (store *fakeStore) Create(ctx context.Context, input PositionInput) (Position, error) {
	store.created = input
	return Position{ID: 9, Title: input.Title}, nil
}

func (store *fakeStore) Update(ctx context.Context, id int64, input PositionInput) error {
	store.updatedID, store.updated = id, input
	return nil
}

func (store *fakeStore) Delete(ctx context.Context, id int64) error {
	store.deletedID = id
	return nil
}

func (store *fakeStore) SetStatus(ctx context.Context, id int64, status int) error {
	store.statusID, store.status = id, status
	return nil
}

func TestPositionRoutesPreserveLegacyListAndDetailPayloads(t *testing.T) {
	store := &fakeStore{positions: []Position{{ID: 7, Title: "销售", DepartmentID: 4, Description: "客户", Sort: 3, Status: 1, CreatedAt: time.Date(2026, 7, 28, 9, 10, 11, 0, time.UTC)}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	listRequest := httptest.NewRequest(http.MethodGet, "/position/list-data/?keyword=%E9%94%80%E5%94%AE&status=1&page=2&page_size=10", nil)
	listResponse := httptest.NewRecorder()
	mux.ServeHTTP(listResponse, listRequest)
	if listResponse.Code != http.StatusOK || store.filter.Keyword != "销售" || store.filter.Status == nil || *store.filter.Status != 1 || store.filter.Page != 2 || store.filter.PageSize != 10 {
		t.Fatalf("legacy list query was not preserved: status=%d filter=%#v", listResponse.Code, store.filter)
	}
	var listPayload map[string]any
	if err := json.Unmarshal(listResponse.Body.Bytes(), &listPayload); err != nil {
		t.Fatalf("decode list: %v", err)
	}
	if listPayload["code"] != float64(0) || listPayload["count"] != float64(1) || listPayload["data"].([]any)[0].(map[string]any)["create_time"] != "2026-07-28 09:10:11" {
		t.Fatalf("unexpected legacy list payload: %#v", listPayload)
	}

	detailResponse := httptest.NewRecorder()
	mux.ServeHTTP(detailResponse, httptest.NewRequest(http.MethodGet, "/position/api/7/", nil))
	var detailPayload map[string]any
	if err := json.Unmarshal(detailResponse.Body.Bytes(), &detailPayload); err != nil {
		t.Fatalf("decode detail: %v", err)
	}
	data := detailPayload["data"].(map[string]any)
	if detailPayload["code"] != float64(0) || data["did"] != float64(4) || data["desc"] != "客户" {
		t.Fatalf("unexpected legacy detail payload: %#v", detailPayload)
	}
}

func TestPositionRoutesValidateAndMutateLegacyForms(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	invalidResponse := httptest.NewRecorder()
	mux.ServeHTTP(invalidResponse, httptest.NewRequest(http.MethodPost, "/position/add/", strings.NewReader("title=&did=")))
	if !strings.Contains(invalidResponse.Body.String(), "表单验证失败") {
		t.Fatalf("invalid legacy position form must return validation payload: %s", invalidResponse.Body.String())
	}

	form := url.Values{"title": {"销售"}, "did": {"4"}, "sort": {"2"}, "status": {"1"}, "desc": {"客户"}}
	createRequest := httptest.NewRequest(http.MethodPost, "/position/add/", strings.NewReader(form.Encode()))
	createRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	createResponse := httptest.NewRecorder()
	mux.ServeHTTP(createResponse, createRequest)
	if store.created.Title != "销售" || store.created.DepartmentID != 4 || !strings.Contains(createResponse.Body.String(), "岗位创建成功") {
		t.Fatalf("legacy position create was not preserved: input=%#v response=%s", store.created, createResponse.Body.String())
	}

	updateResponse := httptest.NewRecorder()
	updateRequest := httptest.NewRequest(http.MethodPost, "/position/edit/7/", strings.NewReader(form.Encode()))
	updateRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(updateResponse, updateRequest)
	if store.updatedID != 7 || !strings.Contains(updateResponse.Body.String(), "岗位信息更新成功") {
		t.Fatalf("legacy position update was not preserved: id=%d response=%s", store.updatedID, updateResponse.Body.String())
	}

	disableRequest := httptest.NewRequest(http.MethodPost, "/position/disable/", strings.NewReader("id=7"))
	disableRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	disableResponse := httptest.NewRecorder()
	mux.ServeHTTP(disableResponse, disableRequest)
	if store.statusID != 7 || store.status != 0 || !strings.Contains(disableResponse.Body.String(), "岗位已禁用") {
		t.Fatalf("legacy position disable was not preserved: %#v %s", store, disableResponse.Body.String())
	}

	deleteResponse := httptest.NewRecorder()
	mux.ServeHTTP(deleteResponse, httptest.NewRequest(http.MethodDelete, "/position/delete/7/", nil))
	if store.deletedID != 7 || !strings.Contains(deleteResponse.Body.String(), "岗位删除成功") {
		t.Fatalf("legacy position delete was not preserved: id=%d response=%s", store.deletedID, deleteResponse.Body.String())
	}
}
