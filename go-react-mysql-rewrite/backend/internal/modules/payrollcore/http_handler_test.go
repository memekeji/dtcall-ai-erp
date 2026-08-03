package payrollcore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	created   PeriodInput
	generated int64
	paid      int64
}

func (s *fakeStore) ListPeriods(context.Context) ([]Period, error) {
	return []Period{{ID: 1, Name: "2026年8月"}}, nil
}
func (s *fakeStore) CreatePeriod(_ context.Context, in PeriodInput) (Period, error) {
	s.created = in
	return Period{ID: 1, Name: in.Name}, nil
}
func (s *fakeStore) GeneratePayslips(_ context.Context, id int64) (int, error) {
	s.generated = id
	return 3, nil
}
func (s *fakeStore) ListPayslips(context.Context, int64) ([]Payslip, error) {
	return []Payslip{{ID: 4, EmployeeName: "张三"}}, nil
}
func (s *fakeStore) MarkPaid(_ context.Context, id int64) error { s.paid = id; return nil }
func TestPayrollLegacyRoutes(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	form := url.Values{"year": {"2026"}, "month": {"8"}}
	request := httptest.NewRequest(http.MethodPost, "/payroll/periods/create/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if store.created.Name != "2026年8月" || !strings.Contains(response.Body.String(), `"code":0`) {
		t.Fatal(response.Body.String())
	}
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/payroll/periods/1/generate/", nil))
	if store.generated != 1 {
		t.Fatal(store.generated)
	}
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/payroll/payslips/4/paid/", nil))
	if store.paid != 4 {
		t.Fatal(store.paid)
	}
}

func TestPayrollLegacyPagesRedirectToReactWorkspace(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	for _, path := range []string{"/payroll/", "/payroll/periods/", "/payroll/payslips/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusTemporaryRedirect || response.Header().Get("Location") != "/#payroll" {
			t.Fatalf("%s: unexpected redirect: %d %q", path, response.Code, response.Header().Get("Location"))
		}
	}
}
