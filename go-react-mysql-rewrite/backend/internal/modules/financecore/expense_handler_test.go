package financecore

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items   []Expense
	input   Input
	deleted int64
	creator int64

	submittedExpenseID int64
	submittedUserID    int64
	approvalID         int64
	approvalErr        error
	processErrors      map[int64]error
	processed          []approvalProcessCall
}

type approvalProcessCall struct {
	userID, expenseID int64
	action, notes     string
}

func (s *fakeStore) List(context.Context, int64, string) ([]Expense, int, error) {
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, creator int64, v Input) (Expense, error) {
	s.input = v
	s.creator = creator
	return Expense{ID: 1, Code: "BX1"}, nil
}
func (s *fakeStore) Update(_ context.Context, _ int64, v Input) error { s.input = v; return nil }
func (s *fakeStore) Delete(_ context.Context, id int64) error         { s.deleted = id; return nil }
func (s *fakeStore) SubmitExpenseApproval(_ context.Context, userID, expenseID int64) (int64, error) {
	s.submittedUserID, s.submittedExpenseID = userID, expenseID
	if s.approvalErr != nil {
		return 0, s.approvalErr
	}
	return s.approvalID, nil
}
func (s *fakeStore) ProcessExpenseApproval(_ context.Context, userID, expenseID int64, action, notes string) error {
	s.processed = append(s.processed, approvalProcessCall{userID: userID, expenseID: expenseID, action: action, notes: notes})
	if err := s.processErrors[expenseID]; err != nil {
		return err
	}
	return s.approvalErr
}
func TestExpenseCRUD(t *testing.T) {
	s := &fakeStore{items: []Expense{{ID: 1, Code: "BX1", Cost: "10.00"}}}
	m := http.NewServeMux()
	NewHandler(s, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest("GET", "/finance/expense/datalist/", nil))
	if !strings.Contains(r.Body.String(), "BX1") {
		t.Fatal(r.Body.String())
	}
	f := url.Values{"cost": {"10.5"}, "income_month": {"202607"}, "expense_time": {"1753747200"}, "remark": {"交通"}}
	r = httptest.NewRecorder()
	q := httptest.NewRequest("POST", "/finance/expense/add/", strings.NewReader(f.Encode()))
	q.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	m.ServeHTTP(r, q)
	if r.Code != 200 || s.input.Cost != "10.5" || s.creator != 9 {
		t.Fatal(r.Body.String())
	}
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest("POST", "/finance/expense/del/1/", nil))
	if s.deleted != 1 {
		t.Fatal(r.Body.String())
	}
}

func TestExpenseLegacyReimbursementRoutes(t *testing.T) {
	s := &fakeStore{items: []Expense{{ID: 1, Code: "BX1", Cost: "10.00"}}}
	m := http.NewServeMux()
	NewHandler(s, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(m)

	response := httptest.NewRecorder()
	m.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/finance/reimbursement/datalist/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "BX1") {
		t.Fatalf("legacy list=%d %s", response.Code, response.Body.String())
	}

	form := url.Values{"id": {"1"}}
	response = httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/reimbursement/del/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	m.ServeHTTP(response, request)
	if response.Code != http.StatusOK || s.deleted != 1 {
		t.Fatalf("legacy delete=%d %s", response.Code, response.Body.String())
	}
}

func TestExpenseDeleteSupportsPythonFormRoute(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	form := url.Values{"id": {"7"}}
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/expense/del/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.deleted != 7 {
		t.Fatalf("form delete=%d deleted=%d body=%s", response.Code, store.deleted, response.Body.String())
	}
}

func TestExpenseDeleteRequiresLogin(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/finance/expense/del/1/", nil))
	if !strings.Contains(response.Body.String(), `"code":401`) || store.deleted != 0 {
		t.Fatalf("unauthenticated delete=%s deleted=%d", response.Body.String(), store.deleted)
	}
}

func TestExpenseApprovalSubmissionPersistsApprovalAndSupportsLegacyRoute(t *testing.T) {
	store := &fakeStore{approvalID: 41}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, route := range []string{"/finance/expense/submit/", "/finance/reimbursement/submit/"} {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, route, strings.NewReader(`{"expense_id":7}`))
		request.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"approval_id":41`) || store.submittedUserID != 9 || store.submittedExpenseID != 7 {
			t.Fatalf("submit route %s: %d %s", route, response.Code, response.Body.String())
		}
	}
}

func TestExpenseApprovalProcessesSingleAndBatchWithPartialFailure(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	single := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/expense/approve/", strings.NewReader(`{"expense_id":4,"action":"approved","notes":"票据齐全"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(single, request)
	if single.Code != http.StatusOK || !strings.Contains(single.Body.String(), "审批操作成功") || len(store.processed) != 1 || store.processed[0] != (approvalProcessCall{userID: 8, expenseID: 4, action: "approve", notes: "票据齐全"}) {
		t.Fatalf("single approval: %d %s %#v", single.Code, single.Body.String(), store.processed)
	}

	store.processErrors = map[int64]error{5: errors.New("当前用户没有待处理审批任务")}
	batch := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/finance/reimbursement/batch-approve/", strings.NewReader(`{"ids":[4,5],"action":"approve","comment":"同意"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(batch, request)
	if batch.Code != http.StatusOK || !strings.Contains(batch.Body.String(), `"code":1`) || !strings.Contains(batch.Body.String(), `"id":4`) || !strings.Contains(batch.Body.String(), "当前用户没有待处理审批任务") || len(store.processed) != 3 {
		t.Fatalf("batch approval: %d %s %#v", batch.Code, batch.Body.String(), store.processed)
	}
}

func TestExpenseApprovalRejectsUnauthenticatedAndMissingApproval(t *testing.T) {
	unauthenticatedStore := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(unauthenticatedStore).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/finance/expense/submit/", strings.NewReader(`{"expense_id":1}`)))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":401`) || unauthenticatedStore.submittedExpenseID != 0 {
		t.Fatalf("unauthenticated submit: %d %s", response.Code, response.Body.String())
	}

	missingApprovalStore := &fakeStore{approvalErr: ErrExpenseApprovalNotFound}
	mux = http.NewServeMux()
	NewHandler(missingApprovalStore, WithUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	response = httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/reimbursement/approve/", strings.NewReader(`{"expense_id":1,"action":"reject"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "该报销尚未提交审批") {
		t.Fatalf("missing approval: %d %s", response.Code, response.Body.String())
	}
}
