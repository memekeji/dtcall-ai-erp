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
	contractPatch      map[string]any
	contractPatchID    int64
	action             ContractAction
	purchaseItems      []Purchase
	purchaseFilter     PurchaseFilter
	purchaseCreated    PurchaseInput
	purchaseUpdated    PurchaseInput
	purchaseUpdatedID  int64
	purchasePatch      map[string]any
	purchasePatchID    int64
	purchaseDeleted    int64
	purchaseAction     ContractAction
	review             ContractAIReview
	reviews            []ContractAIReview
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
func (s *fakeContractStore) PatchContract(_ context.Context, id int64, patch ContractPatch) error {
	s.contractPatchID = id
	if s.contractPatch == nil {
		s.contractPatch = map[string]any{}
	}
	for key, value := range patch.Fields {
		s.contractPatch[key] = value
	}
	s.updatedID = id
	if value, ok := patch.Fields["name"].(string); ok {
		s.updated.Name = value
	}
	if value, ok := patch.Fields["cate_id"].(int64); ok {
		s.updated.CategoryID = value
	}
	if value, ok := patch.Fields["is_tax"].(int64); ok {
		s.updated.TaxIncluded = value == 1
	}
	return nil
}
func (s *fakeContractStore) DeleteContract(_ context.Context, ids []int64) error {
	if len(ids) != 1 {
		return ErrNotFound
	}
	s.deleted = ids[0]
	return nil
}
func (s *fakeContractStore) GetContract(_ context.Context, id int64) (Contract, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return Contract{}, ErrNotFound
}
func (s *fakeContractStore) CreateAIReview(_ context.Context, review ContractAIReview) (ContractAIReview, error) {
	review.ID = int64(len(s.reviews) + 1)
	review.ReviewVersion = len(s.reviews) + 1
	review.CreatedAt = "2026-08-12 10:00"
	s.review = review
	s.reviews = append(s.reviews, review)
	return review, nil
}
func (s *fakeContractStore) ListAIReviews(_ context.Context, contractID int64) ([]ContractAIReview, error) {
	items := []ContractAIReview{}
	for _, review := range s.reviews {
		if review.ContractID == contractID {
			items = append(items, review)
		}
	}
	return items, nil
}
func (s *fakeContractStore) GetAIReview(_ context.Context, id int64) (ContractAIReview, error) {
	for _, review := range s.reviews {
		if review.ID == id {
			return review, nil
		}
	}
	return ContractAIReview{}, ErrNotFound
}
func (s *fakeContractStore) ListPurchases(_ context.Context, filter PurchaseFilter) ([]Purchase, int, error) {
	s.purchaseFilter = filter
	return s.purchaseItems, len(s.purchaseItems), nil
}
func (s *fakeContractStore) GetPurchase(_ context.Context, id int64) (Purchase, error) {
	for _, item := range s.purchaseItems {
		if item.ID == id {
			return item, nil
		}
	}
	return Purchase{}, ErrNotFound
}
func (s *fakeContractStore) CreatePurchase(_ context.Context, input PurchaseInput) (Purchase, error) {
	s.purchaseCreated = input
	return Purchase{ID: 12, Code: input.Code, Name: input.Name}, nil
}
func (s *fakeContractStore) UpdatePurchase(_ context.Context, id int64, input PurchaseInput) error {
	s.purchaseUpdatedID, s.purchaseUpdated = id, input
	return nil
}
func (s *fakeContractStore) PatchPurchase(_ context.Context, id int64, patch PurchasePatch) error {
	s.purchasePatchID = id
	if s.purchasePatch == nil {
		s.purchasePatch = map[string]any{}
	}
	for key, value := range patch.Fields {
		s.purchasePatch[key] = value
	}
	s.purchaseUpdatedID = id
	if value, ok := patch.Fields["cate_id"].(int64); ok {
		s.purchaseUpdated.CategoryID = value
	}
	return nil
}
func (s *fakeContractStore) DeletePurchase(_ context.Context, ids []int64) error {
	if len(ids) != 1 {
		return ErrNotFound
	}
	s.purchaseDeleted = ids[0]
	return nil
}
func (s *fakeContractStore) TransitionPurchase(_ context.Context, action ContractAction) error {
	s.purchaseAction = action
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

func TestContractSalesUpdateAcceptsLegacyJSONPayload(t *testing.T) {
	store := &fakeContractStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/contract/sales/update/4/", strings.NewReader(`{"code":"HT-2026-003","name":"JSON维护合同","customer_id":9,"customer":"上海客户","category_id":2,"types":1,"cost":"99000.50","sign_time":"2026-07-01","start_time":"2026-07-01","end_time":"2027-06-30","is_tax":1,"tax":"6.00","remark":"JSON更新"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "更新成功") || store.updatedID != 4 || store.updated.Name != "JSON维护合同" || !store.updated.TaxIncluded {
		t.Fatalf("unexpected JSON update: %d %s %#v", response.Code, response.Body.String(), store.updated)
	}
}

func TestContractSalesUpdateSupportsPartialFormAndCategoryAliases(t *testing.T) {
	store := &fakeContractStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	requests := []struct {
		body        string
		contentType string
	}{
		{body: "remark=%E5%B7%B2%E8%A1%A5%E5%85%85", contentType: "application/x-www-form-urlencoded"},
		{body: `{"category_id":6}`, contentType: "application/json"},
		{body: `{"cate_id":7}`, contentType: "application/json"},
	}
	for _, item := range requests {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, "/contract/sales/update/4/", strings.NewReader(item.body))
		request.Header.Set("Content-Type", item.contentType)
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "更新成功") {
			t.Fatalf("partial update returned %d: %s", response.Code, response.Body.String())
		}
	}
	if store.contractPatchID != 4 || store.contractPatch["cate_id"] != int64(7) || store.contractPatch["remark"] != "已补充" {
		t.Fatalf("unexpected contract patch: %d %#v", store.contractPatchID, store.contractPatch)
	}
}

func TestContractRoutesChangeLifecycleState(t *testing.T) {
	store := &fakeContractStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(testContractActor)).Register(mux)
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

func TestContractLifecycleAndApprovalRequireAuthenticatedActor(t *testing.T) {
	store := &fakeContractStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 0, false })).Register(mux)
	for _, request := range []*http.Request{
		httptest.NewRequest(http.MethodPost, "/contract/archive/action/", strings.NewReader(`{"id":4}`)),
		httptest.NewRequest(http.MethodPost, "/contract/sales/approval/action/", strings.NewReader(`{"id":4,"action":"submit"}`)),
		httptest.NewRequest(http.MethodPost, "/contract/purchase/approval/action/", strings.NewReader(`{"id":4,"action":"submit"}`)),
	} {
		request.Header.Set("Content-Type", "application/json")
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusUnauthorized || !strings.Contains(response.Body.String(), `"code":401`) {
			t.Fatalf("unauthenticated mutation returned %d: %s", response.Code, response.Body.String())
		}
	}
	if store.action.ID != 0 || store.purchaseAction.ID != 0 {
		t.Fatalf("unauthenticated request reached persistence: %#v %#v", store.action, store.purchaseAction)
	}
}

func TestContractLegacyAliasesAndLifecycleLists(t *testing.T) {
	store := &fakeContractStore{items: []Contract{{ID: 4, Code: "HT-2026-001", Name: "北京年度服务合同"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	for _, path := range []string{
		"/contract/datalist/?page=1&limit=20",
		"/contract/archive/datalist/?page=1&limit=20",
		"/contract/archivelist/?page=1&limit=20",
		"/contract/terminate/datalist/?page=1&limit=20",
		"/contract/stoplist/?page=1&limit=20",
		"/contract/cancel/datalist/?page=1&limit=20",
		"/contract/voidlist/?page=1&limit=20",
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "北京年度服务合同") {
			t.Fatalf("legacy list route %s returned %d: %s", path, response.Code, response.Body.String())
		}
	}
}

func TestContractApprovalActionCompatibilityRoute(t *testing.T) {
	store := &fakeContractStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(testContractActor)).Register(mux)

	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/contract/sales/approval/action/", strings.NewReader(`{"id":4,"action":"submit"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "已提交审批") || store.action.ID != 4 || store.action.Kind != "approval_submit" {
		t.Fatalf("unexpected approval action response: %d %s %#v", response.Code, response.Body.String(), store.action)
	}
}

func TestContractPurchaseCompatibilityListRoute(t *testing.T) {
	store := &fakeContractStore{purchaseItems: []Purchase{{ID: 7, Code: "CG-2026-001", Name: "服务器采购", Amount: "28000.00", CheckStatus: 0}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/contract/purchase/datalist/?page=1&limit=20", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "服务器采购") || store.purchaseFilter.Page != 1 {
		t.Fatalf("unexpected purchase list response: %d %s", response.Code, response.Body.String())
	}
}

func TestContractPurchaseCRUDAndApprovalCompatibilityRoutes(t *testing.T) {
	store := &fakeContractStore{purchaseItems: []Purchase{{ID: 7, Code: "CG-2026-001", Name: "服务器采购", Amount: "28000.00"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(testContractActor)).Register(mux)
	form := url.Values{"code": {"CG-2026-002"}, "name": {"网络设备采购"}, "cate_id": {"3"}, "types": {"1"}, "amount": {"38000.00"}, "sign_time": {"2026-07-01"}, "start_time": {"2026-07-01"}, "end_time": {"2026-12-31"}, "remark": {"年度采购"}}
	for _, path := range []string{"/contract/purchase/add/", "/contract/purchase/update/7/"} {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, path, strings.NewReader(form.Encode()))
		request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":0`) {
			t.Fatalf("unexpected purchase write response for %s: %d %s", path, response.Code, response.Body.String())
		}
	}
	if store.purchaseCreated.Code != "CG-2026-002" || store.purchaseUpdatedID != 7 || store.purchaseUpdated.CategoryID != 3 {
		t.Fatalf("unexpected purchase persistence: %#v %#v", store.purchaseCreated, store.purchaseUpdated)
	}
	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/contract/purchase/edit/7/", nil))
	if detail.Code != http.StatusOK || !strings.Contains(detail.Body.String(), "服务器采购") {
		t.Fatalf("unexpected purchase detail: %d %s", detail.Code, detail.Body.String())
	}
	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/contract/purchase/del/", strings.NewReader(`{"id":7}`)))
	if deleted.Code != http.StatusOK || store.purchaseDeleted != 7 {
		t.Fatalf("unexpected purchase delete: %d %s", deleted.Code, deleted.Body.String())
	}
	approval := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/contract/purchase/approval/action/", strings.NewReader(`{"id":7,"action":"submit"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(approval, request)
	if approval.Code != http.StatusOK || store.purchaseAction.Kind != "approval_submit" || !strings.Contains(approval.Body.String(), "已提交审批") {
		t.Fatalf("unexpected purchase approval: %d %s %#v", approval.Code, approval.Body.String(), store.purchaseAction)
	}
	exported := httptest.NewRecorder()
	mux.ServeHTTP(exported, httptest.NewRequest(http.MethodGet, "/contract/purchase/export/", nil))
	if exported.Code != http.StatusOK || !strings.Contains(exported.Header().Get("Content-Disposition"), "attachment") || !strings.Contains(exported.Body.String(), "CG-2026-001") {
		t.Fatalf("unexpected purchase export: %d %#v %s", exported.Code, exported.Header(), exported.Body.String())
	}
}

func testContractActor(*http.Request) (int64, bool) { return 8, true }

func TestContractPurchaseUpdateSupportsPartialFormAndJSON(t *testing.T) {
	store := &fakeContractStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for _, item := range []struct {
		body        string
		contentType string
	}{
		{body: "remark=%E9%A1%B9%E7%9B%AE%E6%9B%B4%E6%96%B0", contentType: "application/x-www-form-urlencoded"},
		{body: `{"prepared_uid":21,"sign_uid":22,"keeper_uid":23}`, contentType: "application/json"},
	} {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, "/contract/purchase/update/7/", strings.NewReader(item.body))
		request.Header.Set("Content-Type", item.contentType)
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "更新成功") {
			t.Fatalf("partial purchase update returned %d: %s", response.Code, response.Body.String())
		}
	}
	if store.purchasePatchID != 7 || store.purchasePatch["prepared_uid"] != int64(21) || store.purchasePatch["sign_uid"] != int64(22) || store.purchasePatch["keeper_uid"] != int64(23) || store.purchasePatch["remark"] != "项目更新" {
		t.Fatalf("unexpected purchase patch: %d %#v", store.purchasePatchID, store.purchasePatch)
	}
}

func TestPurchaseInputRetainsAssigneeIDs(t *testing.T) {
	form := url.Values{"code": {"CG-2026-003"}, "name": {"核心设备采购"}, "cate_id": {"3"}, "amount": {"38000.00"}, "sign_time": {"2026-07-01"}, "start_time": {"2026-07-01"}, "end_time": {"2026-12-31"}, "prepared_uid": {"21"}, "sign_uid": {"22"}, "keeper_uid": {"23"}}
	request := httptest.NewRequest(http.MethodPost, "/contract/purchase/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	input, message := purchaseInput(request)
	if message != "" || input.PreparedUID != 21 || input.SignUID != 22 || input.KeeperUID != 23 {
		t.Fatalf("assignee IDs were not retained: %q %#v", message, input)
	}
}

func TestContractDetailCompatibilityAliases(t *testing.T) {
	store := &fakeContractStore{items: []Contract{{ID: 4, Code: "HT-2026-001", Name: "北京年度服务合同", Content: "年度服务范围"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for _, path := range []string{"/contract/sales/view/4/", "/contract/view/4/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "年度服务范围") {
			t.Fatalf("unexpected detail response for %s: %d %s", path, response.Code, response.Body.String())
		}
	}
}

func TestContractLegacyExportRoutesReturnDownloadResponse(t *testing.T) {
	store := &fakeContractStore{items: []Contract{{ID: 4, Code: "HT-2026-001", Name: "北京年度服务合同", Customer: "北京客户", Cost: "128000.00", CheckStatus: 2}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for _, path := range []string{"/contract/sales/export/", "/contract/archive/export/", "/contract/terminate/export/", "/contract/cancel/export/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Header().Get("Content-Disposition"), "attachment") || !strings.Contains(response.Body.String(), "HT-2026-001") {
			t.Fatalf("unexpected export response for %s: %d %#v %s", path, response.Code, response.Header(), response.Body.String())
		}
	}
}

func TestContractAIReviewCompatibilityRoutesPersistAndExposeReview(t *testing.T) {
	store := &fakeContractStore{items: []Contract{{ID: 4, Name: "年度服务合同", Customer: "北京客户", Cost: "128000.00", Content: "付款应在验收后120日完成，违约责任由乙方承担。"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	risk := httptest.NewRecorder()
	mux.ServeHTTP(risk, httptest.NewRequest(http.MethodGet, "/contract/api/ai/risk-analysis/4/", nil))
	if risk.Code != http.StatusOK || !strings.Contains(risk.Body.String(), "high") || !strings.Contains(risk.Body.String(), "付款") {
		t.Fatalf("unexpected risk analysis: %d %s", risk.Code, risk.Body.String())
	}

	preview := httptest.NewRecorder()
	mux.ServeHTTP(preview, httptest.NewRequest(http.MethodPost, "/contract/ai/review/preview/4/", strings.NewReader(`{"our_role":"甲方"}`)))
	if preview.Code != http.StatusOK || !strings.Contains(preview.Body.String(), "预评估完成") || !strings.Contains(preview.Body.String(), "data_cross_check") {
		t.Fatalf("unexpected preview: %d %s", preview.Code, preview.Body.String())
	}

	review := httptest.NewRecorder()
	mux.ServeHTTP(review, httptest.NewRequest(http.MethodPost, "/contract/ai/review/4/", strings.NewReader(`{"our_role":"甲方"}`)))
	if review.Code != http.StatusOK || !strings.Contains(review.Body.String(), "审查完成") || store.review.ID == 0 || store.review.ContractID != 4 {
		t.Fatalf("unexpected review response: %d %s %#v", review.Code, review.Body.String(), store.review)
	}

	history := httptest.NewRecorder()
	mux.ServeHTTP(history, httptest.NewRequest(http.MethodGet, "/contract/ai/review/history/4/", nil))
	if history.Code != http.StatusOK || !strings.Contains(history.Body.String(), "年度服务合同") {
		t.Fatalf("unexpected history: %d %s", history.Code, history.Body.String())
	}

	status := httptest.NewRecorder()
	mux.ServeHTTP(status, httptest.NewRequest(http.MethodGet, "/contract/ai/review/status/1/", nil))
	if status.Code != http.StatusOK || !strings.Contains(status.Body.String(), "completed") || !strings.Contains(status.Body.String(), "detail_ready") {
		t.Fatalf("unexpected status: %d %s", status.Code, status.Body.String())
	}
}
