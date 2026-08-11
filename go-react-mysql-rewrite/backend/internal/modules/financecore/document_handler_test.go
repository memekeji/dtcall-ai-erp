package financecore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type documentFakeStore struct {
	fakeStore
	invoices       []Invoice
	income         IncomeInput
	payment        PaymentInput
	deletedInvoice int64
	deletedIncome  int64
	deletedPayment int64
}

func (s *documentFakeStore) ListInvoices(context.Context, string) ([]Invoice, int, error) {
	return s.invoices, len(s.invoices), nil
}
func (s *documentFakeStore) CreateInvoice(_ context.Context, input InvoiceInput) (Invoice, error) {
	item := Invoice{ID: 3, Code: input.Code, Amount: input.Amount, InvoiceTitle: input.InvoiceTitle}
	s.invoices = append(s.invoices, item)
	return item, nil
}
func (s *documentFakeStore) UpdateInvoice(context.Context, int64, InvoiceInput) error { return nil }
func (s *documentFakeStore) DeleteInvoice(_ context.Context, id int64) error {
	s.deletedInvoice = id
	return nil
}
func (s *documentFakeStore) ListIncomes(context.Context, string) ([]Income, int, error) {
	return nil, 0, nil
}
func (s *documentFakeStore) CreateIncome(_ context.Context, input IncomeInput) (Income, error) {
	s.income = input
	return Income{ID: 4, InvoiceID: input.InvoiceID, Amount: input.Amount}, nil
}
func (s *documentFakeStore) DeleteIncome(_ context.Context, id int64) error {
	s.deletedIncome = id
	return nil
}
func (s *documentFakeStore) ListPayments(context.Context, string) ([]Payment, int, error) {
	return nil, 0, nil
}
func (s *documentFakeStore) CreatePayment(_ context.Context, input PaymentInput) (Payment, error) {
	s.payment = input
	return Payment{ID: 5, Amount: input.Amount}, nil
}
func (s *documentFakeStore) DeletePayment(_ context.Context, id int64) error {
	s.deletedPayment = id
	return nil
}

func TestFinanceDocumentsCreateAndIncomeLinkage(t *testing.T) {
	store := &documentFakeStore{invoices: []Invoice{{ID: 1, Code: "FP-001", Amount: "100.00"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/finance/invoice/datalist/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "FP-001") {
		t.Fatalf("invoice list=%s", response.Body.String())
	}

	invoice := url.Values{"code": {"FP-002"}, "amount": {"120.50"}, "invoice_title": {"华东客户"}, "invoice_type": {"2"}}
	response = httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/invoice/add/", strings.NewReader(invoice.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "\"code\":0") {
		t.Fatalf("invoice create=%s", response.Body.String())
	}

	income := url.Values{"invoice_id": {"1"}, "amount": {"20.50"}, "income_date": {"2026-08-01"}}
	response = httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/finance/income/add/", strings.NewReader(income.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.income.InvoiceID != 1 || store.income.Amount != "20.50" {
		t.Fatalf("income create=%s input=%+v", response.Body.String(), store.income)
	}
}

func TestFinanceDocumentsRejectInvalidAmounts(t *testing.T) {
	store := &documentFakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/finance/payment/add/", strings.NewReader(url.Values{"amount": {"0"}, "payment_date": {"2026-08-01"}}.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if !strings.Contains(response.Body.String(), "付款金额必须大于0") {
		t.Fatalf("payment validation=%s", response.Body.String())
	}
}

func TestFinanceDocumentDeleteUsesLegacyFormID(t *testing.T) {
	store := &documentFakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, item := range []struct {
		path string
		got  *int64
	}{
		{path: "/finance/invoice/del/", got: &store.deletedInvoice},
		{path: "/finance/income/del/", got: &store.deletedIncome},
		{path: "/finance/payment/del/", got: &store.deletedPayment},
	} {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, item.path, strings.NewReader(url.Values{"id": {"8"}}.Encode()))
		request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusOK || *item.got != 8 {
			t.Fatalf("legacy delete %s=%d %s", item.path, response.Code, response.Body.String())
		}
	}
}

func TestFinanceDocumentLegacyListAliases(t *testing.T) {
	store := &documentFakeStore{invoices: []Invoice{{ID: 1, Code: "FP-001", Amount: "100.00"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, path := range []string{
		"/finance/receiveinvoice/datalist/",
		"/finance/paymentreceive/datalist/",
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":0`) {
			t.Fatalf("legacy list %s=%d %s", path, response.Code, response.Body.String())
		}
	}
}

func TestFinanceDocumentsRequireLogin(t *testing.T) {
	store := &documentFakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for _, item := range []struct {
		method string
		path   string
		body   string
	}{
		{method: http.MethodGet, path: "/finance/invoice/datalist/"},
		{method: http.MethodPost, path: "/finance/invoice/add/", body: "code=FP-001&amount=10&invoice_title=%E5%AE%A2%E6%88%B7&invoice_type=2"},
		{method: http.MethodPost, path: "/finance/income/add/", body: "invoice_id=1&amount=10&income_date=2026-08-10"},
		{method: http.MethodPost, path: "/finance/payment/add/", body: "amount=10&payment_date=2026-08-10"},
	} {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		if item.body != "" {
			request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		}
		mux.ServeHTTP(response, request)
		if !strings.Contains(response.Body.String(), `"code":401`) {
			t.Fatalf("expected login rejection for %s %s: %d %s", item.method, item.path, response.Code, response.Body.String())
		}
	}
}
