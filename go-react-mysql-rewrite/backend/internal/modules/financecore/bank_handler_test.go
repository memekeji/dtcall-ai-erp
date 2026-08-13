package financecore

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type bankFakeStore struct {
	documentFakeStore
	importInput         BankImportInput
	reconciliationInput ReconciliationImportInput
	aliases             map[string][]string
}

func (s *bankFakeStore) FinanceDashboard(context.Context) (map[string]any, error) {
	return map[string]any{"expense_stats": map[string]any{"total_count": 3}, "bank_stats": map[string]any{"unmatched_count": 1}}, nil
}
func (s *bankFakeStore) ImportBankTransactions(_ context.Context, input BankImportInput) (BankImportResult, error) {
	s.importInput = input
	return BankImportResult{CreatedCount: 1, SkippedCount: 1, Items: []BankImportItem{{TransactionNo: "TX-1", Status: "created", BankTransactionID: 10}}}, nil
}
func (s *bankFakeStore) ImportBankReconciliation(_ context.Context, input ReconciliationImportInput) (BankReconciliationResult, error) {
	s.reconciliationInput = input
	return BankReconciliationResult{ReconciliationID: 8, Summary: ReconciliationSummary{MatchedCount: 1, MismatchCount: 1, TotalCount: 2}}, nil
}
func (s *bankFakeStore) GetBankReconciliation(context.Context, int64) (map[string]any, error) {
	return map[string]any{"summary": map[string]any{"total_count": 2}, "items": []map[string]any{{"transaction_no": "TX-1", "status": "matched"}}}, nil
}
func (s *bankFakeStore) BankImportAliases(context.Context) (map[string][]string, error) {
	return s.aliases, nil
}
func (s *bankFakeStore) SaveBankImportAliases(_ context.Context, aliases map[string][]string) (map[string][]string, error) {
	s.aliases = aliases
	return aliases, nil
}

func TestFinanceBankEndpointsImportReconcileAndStatistics(t *testing.T) {
	store := &bankFakeStore{aliases: defaultBankImportAliases()}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	statistics := httptest.NewRecorder()
	mux.ServeHTTP(statistics, httptest.NewRequest(http.MethodGet, "/finance/statistics/", nil))
	if statistics.Code != http.StatusOK || !strings.Contains(statistics.Body.String(), `"expense_stats"`) {
		t.Fatalf("statistics=%d %s", statistics.Code, statistics.Body.String())
	}

	importResponse := httptest.NewRecorder()
	importRequest := httptest.NewRequest(http.MethodPost, "/finance/advanced/bank-transaction/import/", strings.NewReader(`{"account_id":4,"auto_create_related":true,"rows":[{"transaction_no":"TX-1","transaction_date":"2026-08-01 10:00:00","direction":"in","amount":"88.50"},{"transaction_no":"TX-1","transaction_date":"2026-08-01 10:00:00","direction":"in","amount":"88.50"}]}`))
	importRequest.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(importResponse, importRequest)
	if importResponse.Code != http.StatusOK || !strings.Contains(importResponse.Body.String(), `"created_count":1`) || store.importInput.AccountID != 4 || len(store.importInput.Rows) != 2 {
		t.Fatalf("import=%d %s input=%+v", importResponse.Code, importResponse.Body.String(), store.importInput)
	}

	reconcileResponse := httptest.NewRecorder()
	reconcileRequest := httptest.NewRequest(http.MethodPost, "/finance/advanced/bank-reconciliation/import/", strings.NewReader(`{"account_id":4,"period":"2026-08","bank_balance":"100.00","rows":[{"transaction_no":"TX-1","transaction_date":"2026-08-01","amount":"88.50"}]}`))
	reconcileRequest.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(reconcileResponse, reconcileRequest)
	if reconcileResponse.Code != http.StatusOK || !strings.Contains(reconcileResponse.Body.String(), `"reconciliation_id":8`) || store.reconciliationInput.Period != "2026-08" {
		t.Fatalf("reconcile=%d %s input=%+v", reconcileResponse.Code, reconcileResponse.Body.String(), store.reconciliationInput)
	}

	compare := httptest.NewRecorder()
	mux.ServeHTTP(compare, httptest.NewRequest(http.MethodGet, "/finance/advanced/bank-reconciliation/8/compare/", nil))
	if compare.Code != http.StatusOK || !strings.Contains(compare.Body.String(), `"transaction_no":"TX-1"`) {
		t.Fatalf("compare=%d %s", compare.Code, compare.Body.String())
	}
}

func TestFinanceBankTemplateSavesAliasesAndRejectsBadRequests(t *testing.T) {
	store := &bankFakeStore{aliases: defaultBankImportAliases()}
	mux := http.NewServeMux()
	NewHandler(store, WithUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	request := httptest.NewRequest(http.MethodPost, "/finance/advanced/bank-import-template/", strings.NewReader(`{"aliases":{"transaction_no":["自定义流水号"]}}`))
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "自定义流水号") {
		t.Fatalf("aliases=%d %s", response.Code, response.Body.String())
	}

	badRequest := httptest.NewRequest(http.MethodPost, "/finance/advanced/bank-transaction/import/", strings.NewReader(`{"rows":[]}`))
	badRequest.Header.Set("Content-Type", "application/json")
	badResponse := httptest.NewRecorder()
	mux.ServeHTTP(badResponse, badRequest)
	if !strings.Contains(badResponse.Body.String(), "缺少资金账户") {
		t.Fatalf("bad import=%s", badResponse.Body.String())
	}

	var decoded map[string]any
	if err := json.Unmarshal(response.Body.Bytes(), &decoded); err != nil || decoded["code"] != float64(0) {
		t.Fatalf("invalid template response=%s err=%v", response.Body.String(), err)
	}
}
