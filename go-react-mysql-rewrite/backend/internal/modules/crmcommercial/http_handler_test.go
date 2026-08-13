package crmcommercial

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerStore struct {
	quote   Quote
	action  string
	version int64
}

func (s *handlerStore) ListOpportunities(context.Context) ([]Opportunity, error) {
	return []Opportunity{{ID: 1, Name: "年度项目", Stage: "qualification"}}, nil
}
func (s *handlerStore) GetOpportunity(context.Context, int64) (Opportunity, error) {
	return Opportunity{ID: 1, Name: "年度项目", Stage: "qualification", Version: 1}, nil
}
func (s *handlerStore) CreateOpportunity(context.Context, OpportunityInput) (Opportunity, error) {
	return Opportunity{ID: 1}, nil
}
func (s *handlerStore) MoveOpportunity(context.Context, int64, string, int64) (Opportunity, error) {
	return Opportunity{ID: 1, Stage: "proposal"}, nil
}
func (s *handlerStore) ListQuotes(context.Context) ([]Quote, error) { return []Quote{s.quote}, nil }
func (s *handlerStore) GetQuote(context.Context, int64) (Quote, []QuoteLine, error) {
	return s.quote, nil, nil
}
func (s *handlerStore) CreateQuote(context.Context, QuoteInput) (Quote, error) {
	return Quote{ID: 9, Status: QuoteDraft}, nil
}
func (s *handlerStore) SaveQuoteLine(context.Context, int64, QuoteLineInput) (QuoteLine, error) {
	return QuoteLine{ID: 3}, nil
}
func (s *handlerStore) QuoteAction(_ context.Context, _ int64, action string, version int64, reason string) (Quote, Conversion, error) {
	s.action, s.version = action, version
	return Quote{ID: 9, Status: QuoteApproved}, Conversion{OrderID: 10, ContractID: 11}, nil
}
func TestCommercialRoutesExposeOpportunityAndQuoteLifecycle(t *testing.T) {
	store := &handlerStore{quote: Quote{ID: 9, Status: QuoteDraft}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/customer/crm/opportunities/data/", nil))
	if !strings.Contains(list.Body.String(), "年度项目") {
		t.Fatalf("list: %s", list.Body.String())
	}
	request := httptest.NewRequest(http.MethodPost, "/customer/crm/quotes/9/approve/", strings.NewReader(`{"version":4}`))
	request.Header.Set("Content-Type", "application/json")
	result := httptest.NewRecorder()
	mux.ServeHTTP(result, request)
	if !strings.Contains(result.Body.String(), `"code":0`) || store.action != "approve" || store.version != 4 {
		t.Fatalf("action: %s %#v", result.Body.String(), store)
	}
}

func TestCommercialRoutesAcceptFormPostPayload(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	request := httptest.NewRequest(http.MethodPost, "/customer/crm/quotes/9/approve/", strings.NewReader("version=4"))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded;charset=UTF-8")
	result := httptest.NewRecorder()
	mux.ServeHTTP(result, request)
	if !strings.Contains(result.Body.String(), `"code":0`) || store.version != 4 {
		t.Fatalf("form action: %s %#v", result.Body.String(), store)
	}
}

func TestCRMActivityTaskLegacyPageRedirectsToCommercialConsole(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerStore{}).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/customer/crm/activities-tasks/?overdue=1", nil))
	if response.Code != http.StatusTemporaryRedirect || response.Header().Get("Location") != "/#crm-commercial" {
		t.Fatalf("unexpected activity center redirect: %d %q", response.Code, response.Header().Get("Location"))
	}
}
