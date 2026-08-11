package approvalprocess

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"dtcall-rewrite/backend/internal/modules/approvaltype"
)

type fakeStore struct {
	pending          []Pending
	records          []Record
	pendingUser      int64
	actionUser       int64
	actionApprovalID int64
	action           ActionInput
}

func (s *fakeStore) ListPending(_ context.Context, userID int64, _ Filter) ([]Pending, int, error) {
	s.pendingUser = userID
	return s.pending, len(s.pending), nil
}

func (s *fakeStore) Action(_ context.Context, userID, approvalID int64, input ActionInput) (ActionResult, error) {
	s.actionUser, s.actionApprovalID, s.action = userID, approvalID, input
	return ActionResult{Status: "approved", Message: "审批已通过"}, nil
}

func (s *fakeStore) Records(_ context.Context, _ int64, approvalID int64) ([]Record, error) {
	if approvalID != 12 {
		return nil, ErrNotFound
	}
	return s.records, nil
}

func TestApprovalProcessListsCurrentUserPendingTasksAndRecordsActions(t *testing.T) {
	store := &fakeStore{
		pending: []Pending{{ApprovalID: 12, TaskID: 9, Title: "北京出差申请", FlowName: "出差审批", StepName: "部门负责人", Content: "参加行业峰会", Status: "in_review"}},
		records: []Record{{ID: 2, ApprovalID: 12, StepName: "部门负责人", Action: "approve", Comment: "同意", HandlerID: 8}},
	}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	pending := httptest.NewRecorder()
	mux.ServeHTTP(pending, httptest.NewRequest(http.MethodGet, "/approval/pending/api/?page=1&limit=20", nil))
	if pending.Code != http.StatusOK || !strings.Contains(pending.Body.String(), "北京出差申请") || store.pendingUser != 8 {
		t.Fatalf("unexpected pending result: %d %s", pending.Code, pending.Body.String())
	}

	action := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/approval/api/12/action/", strings.NewReader(`{"action":"approve","comment":"同意"}`))
	req.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(action, req)
	if action.Code != http.StatusOK || store.actionUser != 8 || store.actionApprovalID != 12 || store.action.Action != "approve" || store.action.Comment != "同意" || !strings.Contains(action.Body.String(), "审批已通过") {
		t.Fatalf("unexpected action result: %d %s %#v", action.Code, action.Body.String(), store.action)
	}

	records := httptest.NewRecorder()
	mux.ServeHTTP(records, httptest.NewRequest(http.MethodGet, "/approval/12/records/", nil))
	if records.Code != http.StatusOK || !strings.Contains(records.Body.String(), "部门负责人") || !strings.Contains(records.Body.String(), "approve") {
		t.Fatalf("unexpected records result: %d %s", records.Code, records.Body.String())
	}

	legacy := httptest.NewRecorder()
	req = httptest.NewRequest(http.MethodPost, "/oa/approval/submit/12/", strings.NewReader(`{"status":"approved","comment":"兼容提交"}`))
	req.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(legacy, req)
	if legacy.Code != http.StatusOK || store.actionApprovalID != 12 || store.action.Action != "approve" || store.action.Comment != "兼容提交" {
		t.Fatalf("unexpected legacy submit result: %d %s %#v", legacy.Code, legacy.Body.String(), store.action)
	}
}

func TestApprovalProcessRejectsUnauthenticatedAndUnsupportedActions(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	unauthenticated := httptest.NewRecorder()
	mux.ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodGet, "/approval/pending/api/", nil))
	if unauthenticated.Code != http.StatusOK || !strings.Contains(unauthenticated.Body.String(), `"code":401`) {
		t.Fatalf("unexpected unauthenticated result: %d %s", unauthenticated.Code, unauthenticated.Body.String())
	}

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	invalid := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/approval/api/12/action/", strings.NewReader(`{"action":"delegate"}`))
	req.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(invalid, req)
	if invalid.Code != http.StatusOK || !strings.Contains(invalid.Body.String(), "不支持的审批操作") {
		t.Fatalf("unexpected validation result: %d %s", invalid.Code, invalid.Body.String())
	}
}

type approvalTypeRouteStore struct{}

func (approvalTypeRouteStore) List(context.Context, approvaltype.Filter) ([]approvaltype.Type, int, error) {
	return []approvaltype.Type{}, 0, nil
}
func (approvalTypeRouteStore) Create(context.Context, approvaltype.Input) (approvaltype.Type, error) {
	return approvaltype.Type{}, nil
}
func (approvalTypeRouteStore) Update(context.Context, int64, approvaltype.Input) error { return nil }
func (approvalTypeRouteStore) Delete(context.Context, int64) error                     { return nil }

func TestApprovalRecordsRouteCoexistsWithApprovalTypeRoute(t *testing.T) {
	mux := http.NewServeMux()
	approvaltype.NewHandler(approvalTypeRouteStore{}).Register(mux)
	NewHandler(&fakeStore{records: []Record{{ID: 2, ApprovalID: 12, StepName: "部门负责人"}}}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	for _, path := range []string{"/approval/12/records/", "/approval/approval_type/"} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, path, nil))
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("route %s failed: %d %s", path, recorder.Code, recorder.Body.String())
		}
	}
}
