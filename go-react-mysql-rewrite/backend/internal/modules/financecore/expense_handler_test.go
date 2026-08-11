package financecore

import (
	"context"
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
