package invoicerequest

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items    []Request
	created  Input
	creator  int64
	approved int64
	action   string
}

func (s *fakeStore) List(context.Context, int64, string) ([]Request, int, error) { return s.items, len(s.items), nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Request, error) {
	for _, item := range s.items { if item.ID == id { return item, nil } }
	return Request{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, userID int64, input Input) (Request, error) {
	s.creator, s.created = userID, input
	return Request{ID: 3, OrderID: input.OrderID, Amount: input.Amount, InvoiceTitle: input.InvoiceTitle, Status: "pending"}, nil
}
func (s *fakeStore) Approve(_ context.Context, userID, requestID int64, action, comment string) (Request, error) {
	s.approved, s.action = requestID, action
	return Request{ID: requestID, Status: "invoiced", ReviewerID: userID, ReviewComment: comment, InvoiceID: 8}, nil
}

func TestLegacyInvoiceRequestRoutesListCreateDetailAndApprove(t *testing.T) {
	store := &fakeStore{items: []Request{{ID: 1, OrderID: 7, OrderNumber: "ORD-001", CustomerName: "华东客户", Amount: "1200.00", InvoiceType: 2, InvoiceTitle: "华东客户", Status: "pending", StatusDisplay: "待审核"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, path := range []string{"/finance/invoice-request/", "/finance/invoice-request/datalist/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "ORD-001") || !strings.Contains(response.Body.String(), "华东客户") {
			t.Fatalf("list %s: %d %s", path, response.Code, response.Body.String())
		}
	}

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/finance/invoice-request/detail/1/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "1200.00") {
		t.Fatalf("detail: %d %s", response.Code, response.Body.String())
	}

	form := url.Values{"order_id": {"7"}, "amount": {"500.50"}, "invoice_type": {"2"}, "invoice_title": {"华东客户"}, "tax_number": {"9131"}, "reason": {"阶段验收"}}
	response = httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/invoice-request/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.creator != 9 || store.created.Amount != "500.50" || !strings.Contains(response.Body.String(), `"code":0`) {
		t.Fatalf("create: %d %s %+v", response.Code, response.Body.String(), store)
	}

	response = httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/finance/invoice-request/approval/", strings.NewReader(`{"request_id":1,"action":"approved","comment":"同意"}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.approved != 1 || store.action != "approved" || !strings.Contains(response.Body.String(), "审批成功") {
		t.Fatalf("approval: %d %s %+v", response.Code, response.Body.String(), store)
	}
}

func TestInvoiceRequestRejectsInvalidCreateAndUnauthenticatedRequest(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/invoice-request/add/", strings.NewReader("order_id=0&amount=0"))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if !strings.Contains(response.Body.String(), "请选择关联订单") { t.Fatalf("validation: %s", response.Body.String()) }

	mux = http.NewServeMux()
	NewHandler(store).Register(mux)
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/finance/invoice-request/datalist/", nil))
	if !strings.Contains(response.Body.String(), `"code":401`) { t.Fatalf("login: %s", response.Body.String()) }
}
