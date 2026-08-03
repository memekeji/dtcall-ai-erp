package contractcore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeContractStore struct {
	fakeSupplierStore
	items              []Contract
	filter             ContractFilter
	created, updated   ContractInput
	updatedID, deleted int64
	action             ContractAction
}

func (s *fakeContractStore) TransitionContract(_ context.Context, action ContractAction) error {
	s.action = action
	return nil
}

func (s *fakeContractStore) ListContracts(_ context.Context, filter ContractFilter) ([]Contract, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}
func (s *fakeContractStore) CreateContract(_ context.Context, input ContractInput) (Contract, error) {
	s.created = input
	return Contract{ID: 8, Code: input.Code, Name: input.Name}, nil
}
func (s *fakeContractStore) UpdateContract(_ context.Context, id int64, input ContractInput) error {
	s.updatedID, s.updated = id, input
	return nil
}
func (s *fakeContractStore) DeleteContract(_ context.Context, ids []int64) error {
	if len(ids) != 1 {
		return ErrNotFound
	}
	s.deleted = ids[0]
	return nil
}

func TestContractRoutesListAndMutateSalesContracts(t *testing.T) {
	store := &fakeContractStore{items: []Contract{{ID: 4, Code: "HT-2026-001", Name: "北京年度服务合同", Customer: "北京客户", CategoryID: 2, Cost: "128000.00", CheckStatus: 0}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/contract/sales/datalist/?search=%E5%8C%97%E4%BA%AC&status=0&page=2&limit=10", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "北京年度服务合同") || store.filter.Search != "北京" || store.filter.Status != 0 || store.filter.Page != 2 || store.filter.Limit != 10 {
		t.Fatalf("unexpected list: %d %s %#v", listed.Code, listed.Body.String(), store.filter)
	}

	form := url.Values{"code": {"HT-2026-002"}, "name": {"上海维护合同"}, "customer_id": {"9"}, "customer": {"上海客户"}, "category_id": {"2"}, "types": {"1"}, "cost": {"99000.50"}, "sign_time": {"2026-07-01"}, "start_time": {"2026-07-01"}, "end_time": {"2027-06-30"}, "is_tax": {"true"}, "tax": {"6.00"}, "remark": {"年度续约"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/contract/sales/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Code != "HT-2026-002" || store.created.CustomerID != 9 || store.created.Cost != "99000.50" || !store.created.TaxIncluded || !strings.Contains(created.Body.String(), `"id":8`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/contract/sales/update/4/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.updatedID != 4 || store.updated.Name != "上海维护合同" {
		t.Fatalf("unexpected update: %d %s %#v", edited.Code, edited.Body.String(), store.updated)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/contract/sales/del/", strings.NewReader(`{"id":4}`)))
	if deleted.Code != http.StatusOK || store.deleted != 4 || !strings.Contains(deleted.Body.String(), "删除成功") {
		t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String())
	}
}

func TestContractRoutesRequireCoreFields(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeContractStore{}).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/contract/sales/add/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "请填写合同必填信息") {
		t.Fatalf("unexpected validation: %d %s", response.Code, response.Body.String())
	}
}

func TestContractRoutesChangeLifecycleState(t *testing.T) {
	store := &fakeContractStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/contract/terminate/action/", strings.NewReader(`{"id":4,"remark":"客户取消项目"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.action.ID != 4 || store.action.Kind != "terminate" || store.action.Remark != "客户取消项目" || !strings.Contains(response.Body.String(), "终止成功") {
		t.Fatalf("unexpected lifecycle response: %d %s %#v", response.Code, response.Body.String(), store.action)
	}

	response = httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/contract/archive/unarchive/", strings.NewReader(`{"id":4}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(response, request)
	if store.action.Kind != "unarchive" || !strings.Contains(response.Body.String(), "取消归档成功") {
		t.Fatalf("unexpected unarchive response: %s %#v", response.Body.String(), store.action)
	}
}
