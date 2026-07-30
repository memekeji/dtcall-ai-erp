package employee

import (
	"context"
	"dtcall-rewrite/backend/internal/auth/password"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	filter        Filter
	items         []Employee
	input         Input
	deletedIDs    []int64
	changedStatus int
	resetHash     string
	requestedID   int64
	created       Employee
	rewardInput   RewardInput
	careInput     CareInput
	contractInput ContractInput
	rewards       []RewardPunishment
	cares         []Care
	contracts     []Contract
}

func (s *fakeStore) List(_ context.Context, f Filter) ([]Employee, int64, error) {
	s.filter = f
	return s.items, int64(len(s.items)), nil
}
func (s *fakeStore) Get(_ context.Context, id int64) (Employee, error) {
	s.requestedID = id
	if len(s.items) == 0 {
		return Employee{}, ErrNotFound
	}
	return s.items[0], nil
}
func (s *fakeStore) Create(_ context.Context, v Input) (Employee, error) {
	s.input = v
	if s.created.ID == 0 {
		s.created.ID = 8
	}
	return s.created, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, v Input) error {
	s.requestedID, s.input = id, v
	return nil
}
func (s *fakeStore) DeleteMany(_ context.Context, ids []int64) (int64, error) {
	s.deletedIDs = ids
	return int64(len(ids)), nil
}
func (s *fakeStore) SetStatus(_ context.Context, id int64, status int) error {
	s.requestedID, s.changedStatus = id, status
	return nil
}
func (s *fakeStore) ResetPassword(_ context.Context, id int64, encoded string) error {
	s.requestedID, s.resetHash = id, encoded
	return nil
}
func (s *fakeStore) EmployeeFile(context.Context, int64) (EmployeeFile, error) {
	return EmployeeFile{EmployeeID: 7, IDCard: "110"}, nil
}
func (s *fakeStore) Transfers(context.Context, RecordFilter) ([]Transfer, int64, error) {
	return []Transfer{{ID: 1, EmployeeName: "张三"}}, 1, nil
}
func (s *fakeStore) Dimissions(context.Context, RecordFilter) ([]Dimission, int64, error) {
	return []Dimission{{ID: 2, EmployeeName: "李四"}}, 1, nil
}
func (s *fakeStore) Rewards(context.Context, RewardFilter) ([]RewardPunishment, int64, error) {
	return s.rewards, int64(len(s.rewards)), nil
}
func (s *fakeStore) CreateReward(_ context.Context, input RewardInput) (RewardPunishment, error) {
	s.rewardInput = input
	return RewardPunishment{ID: 31}, nil
}
func (s *fakeStore) UpdateReward(_ context.Context, id int64, input RewardInput) error {
	s.requestedID, s.rewardInput = id, input
	return nil
}
func (s *fakeStore) DeleteReward(_ context.Context, id int64) error {
	s.requestedID = id
	return nil
}
func (s *fakeStore) Cares(context.Context, CareFilter) ([]Care, int64, error) {
	return s.cares, int64(len(s.cares)), nil
}
func (s *fakeStore) CreateCare(_ context.Context, input CareInput) (Care, error) {
	s.careInput = input
	return Care{ID: 41}, nil
}
func (s *fakeStore) UpdateCare(_ context.Context, id int64, input CareInput) error {
	s.requestedID, s.careInput = id, input
	return nil
}
func (s *fakeStore) DeleteCare(_ context.Context, id int64) error {
	s.requestedID = id
	return nil
}
func (s *fakeStore) Contracts(context.Context, RecordFilter) ([]Contract, int64, error) {
	return s.contracts, int64(len(s.contracts)), nil
}
func (s *fakeStore) Contract(_ context.Context, id int64) (Contract, error) {
	s.requestedID = id
	if len(s.contracts) == 0 {
		return Contract{}, ErrNotFound
	}
	return s.contracts[0], nil
}
func (s *fakeStore) CreateContract(_ context.Context, input ContractInput) (Contract, error) {
	s.contractInput = input
	return Contract{ID: 51}, nil
}
func (s *fakeStore) UpdateContract(_ context.Context, id int64, input ContractInput) error {
	s.requestedID, s.contractInput = id, input
	return nil
}
func (s *fakeStore) DeleteContract(_ context.Context, id int64) error {
	s.requestedID = id
	return nil
}
func TestEmployeeListPreservesLegacyFiltersAndPayload(t *testing.T) {
	store := &fakeStore{items: []Employee{{ID: 7, Username: "zhang", Name: "张三", JobNumber: "S001", Mobile: "138", DepartmentName: "销售", PositionName: "销售", Status: 1, EntryAt: time.Date(2026, 1, 2, 0, 0, 0, 0, time.UTC)}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/user/admin/list/?page=2&limit=10&keyword=%E5%BC%A0&dept_id=4&status=1", nil))
	if store.filter.Page != 2 || store.filter.Limit != 10 || store.filter.DepartmentID != 4 || store.filter.Status == nil || *store.filter.Status != 1 {
		t.Fatalf("filters not preserved: %#v", store.filter)
	}
	var p map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &p)
	if p["code"] != float64(0) || p["count"] != float64(1) || p["data"].([]any)[0].(map[string]any)["entry_time"] != "2026-01-02" {
		t.Fatalf("unexpected employee payload: %#v", p)
	}
}

func TestEmployeePersonnelRecordRoutes(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for path, expected := range map[string]string{
		"/user/employee/7/file/":                                "110",
		"/user/employee/transfer/?employee_id=7&status=pending": "张三",
		"/user/employee/dimission/?employee_id=8":               "李四",
	} {
		rr := httptest.NewRecorder()
		mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, path, nil))
		if !strings.Contains(rr.Body.String(), expected) {
			t.Fatalf("%s missing %q: %s", path, expected, rr.Body.String())
		}
	}
}

func TestEmployeeRewardCareAndContractLegacyRoutesAreRegistered(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	for _, path := range []string{
		"/user/reward-punishment/",
		"/user/employee-care/",
		"/user/employee-contract/",
	} {
		rr := httptest.NewRecorder()
		mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, path, nil))
		if rr.Code == http.StatusNotFound {
			t.Fatalf("legacy personnel route %s is not registered", path)
		}
	}
}

func TestPersonnelCreatesBindExecutorToVerifiedSession(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithActor(func(context.Context) (int64, bool) { return 99, true })).Register(mux)

	responses := map[string]map[string]any{}
	for _, request := range []struct {
		path string
		body string
	}{
		{"/user/reward-punishment/add/", "employee=7&type=reward&level=monetary&title=%E5%AD%A3%E5%BA%A6%E5%A5%96&reason=%E4%B8%9A%E7%BB%A9&amount=100.50&effective_date=2026-01-02&executor=1"},
		{"/user/employee-care/add/", "employee=8&care_type=birthday&title=%E7%94%9F%E6%97%A5&content=%E7%A5%9D%E7%A6%8F&care_date=2026-01-02&amount=200&executor=1"},
	} {
		rr := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, request.path, strings.NewReader(request.body))
		req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		mux.ServeHTTP(rr, req)
		if rr.Code != http.StatusOK {
			t.Fatalf("%s returned %d: %s", request.path, rr.Code, rr.Body.String())
		}
		var payload map[string]any
		if err := json.Unmarshal(rr.Body.Bytes(), &payload); err != nil {
			t.Fatalf("%s returned invalid JSON: %v", request.path, err)
		}
		responses[request.path] = payload
	}
	if store.rewardInput.ExecutorID != 99 || store.careInput.ExecutorID != 99 {
		t.Fatalf("executors must come from verified session, reward=%d care=%d", store.rewardInput.ExecutorID, store.careInput.ExecutorID)
	}
	if store.rewardInput.Title != "季度奖" || store.careInput.Content != "祝福" {
		t.Fatalf("personnel form fields were not preserved: reward=%#v care=%#v", store.rewardInput, store.careInput)
	}
	if _, ok := responses["/user/employee-care/add/"]["data"]; ok {
		t.Fatalf("employee care create response must preserve its legacy success/message contract: %#v", responses["/user/employee-care/add/"])
	}
}

func TestPersonnelContractLegacyWriteAndDetailRoutes(t *testing.T) {
	store := &fakeStore{contracts: []Contract{{ID: 51, ContractNumber: "HT-001", Status: "active"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	body := strings.NewReader("employee=7&department=4&contract_type=fixed&contract_number=HT-002&start_date=2026-01-01&end_date=2027-01-01&salary=8000.00&position=%E5%BC%80%E5%8F%91")
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/user/employee-contract/add/", body)
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)
	if store.contractInput.EmployeeID != 7 || store.contractInput.DepartmentID != 4 || store.contractInput.Salary != "8000.00" {
		t.Fatalf("contract form fields were not preserved: %#v", store.contractInput)
	}

	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/user/employee-contract/51/", nil))
	if !strings.Contains(detail.Body.String(), "HT-001") || store.requestedID != 51 {
		t.Fatalf("contract detail route was not dispatched: %s", detail.Body.String())
	}
}

func TestEmployeeCreateHashesPasswordAndPreservesFormFields(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	body := strings.NewReader("username=zhang&password=secret&name=%E5%BC%A0%E4%B8%89&mobile=138&did=4&position_id=2&type=%E6%AD%A3%E5%BC%8F%E5%91%98%E5%B7%A5&status=1&entry_time=2026-01-02&job_number=S001&secondary_departments%5B%5D=5&secondary_departments%5B%5D=6")
	rr := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/user/admin/create/", body)
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, request)
	if store.input.Username != "zhang" || store.input.JobNumber != "S001" || store.input.DepartmentID != 4 || len(store.input.SecondaryDepartmentIDs) != 2 {
		t.Fatalf("create fields were not preserved: %#v", store.input)
	}
	if store.input.Password == "secret" {
		t.Fatal("plaintext password reached store")
	}
	if ok, err := password.VerifyDjangoPBKDF2SHA256("secret", store.input.Password); err != nil || !ok {
		t.Fatalf("stored password hash must verify, ok=%v err=%v", ok, err)
	}
	var payload map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &payload)
	if payload["code"] != float64(0) || payload["data"].(map[string]any)["id"] != float64(8) {
		t.Fatalf("unexpected create response: %#v", payload)
	}
}

func TestEmployeeDynamicActionsMatchLegacyRoutes(t *testing.T) {
	store := &fakeStore{items: []Employee{{ID: 7, Username: "zhang", Name: "张三", DepartmentID: 4, PositionID: 2}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	status := httptest.NewRecorder()
	statusRequest := httptest.NewRequest(http.MethodPost, "/user/employee/7/change-status/", strings.NewReader("status=2"))
	statusRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(status, statusRequest)
	if store.requestedID != 7 || store.changedStatus != 2 {
		t.Fatalf("status route was not dispatched: id=%d status=%d", store.requestedID, store.changedStatus)
	}

	reset := httptest.NewRecorder()
	resetRequest := httptest.NewRequest(http.MethodPost, "/user/employee/7/reset-password/", strings.NewReader("password=new-secret"))
	resetRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(reset, resetRequest)
	if store.requestedID != 7 || store.resetHash == "" || store.resetHash == "new-secret" {
		t.Fatalf("reset route did not hash password: %#v", store)
	}

	deleteResponse := httptest.NewRecorder()
	deleteRequest := httptest.NewRequest(http.MethodPost, "/user/admin/delete/", strings.NewReader("ids%5B%5D=7&ids%5B%5D=8"))
	deleteRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(deleteResponse, deleteRequest)
	if len(store.deletedIDs) != 2 || store.deletedIDs[0] != 7 || store.deletedIDs[1] != 8 {
		t.Fatalf("delete route was not dispatched: %#v", store.deletedIDs)
	}
}
