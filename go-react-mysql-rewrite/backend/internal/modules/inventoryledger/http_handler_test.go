package inventoryledger

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	balanceFilter     BalanceFilter
	transactionFilter TransactionFilter
}

func (s *fakeStore) ListBalances(_ context.Context, filter BalanceFilter) ([]Balance, BalanceSummary, error) {
	s.balanceFilter = filter
	return []Balance{{ID: 3, ItemCode: "AL-01", ItemName: "铝板", WarehouseName: "主仓", Quantity: 12, AvailableQuantity: 10, TotalCost: 240, Status: "normal"}}, BalanceSummary{TotalQuantity: 12, TotalValue: 240}, nil
}

func (s *fakeStore) ListTransactions(_ context.Context, filter TransactionFilter) ([]Transaction, error) {
	s.transactionFilter = filter
	return []Transaction{{ID: 5, TransactionType: "stock_in", TransactionCode: "IN-001", ItemCode: "AL-01", ItemName: "铝板", Quantity: 12, BeforeQuantity: 0, AfterQuantity: 12}}, nil
}
func (s *fakeStore) ReportSummary(context.Context, BalanceFilter) (ReportSummary, error) {
	return ReportSummary{TotalItems: 1, TotalQuantity: 12, TotalValue: 240}, nil
}
func (s *fakeStore) ReportTransactions(context.Context, TransactionFilter) (TransactionReport, error) {
	return TransactionReport{TotalIn: 12, Transactions: []Transaction{}}, nil
}
func (s *fakeStore) ReportValuation(_ context.Context, warehouseID int64) (ValuationReport, error) {
	return ValuationReport{TotalValue: 240, Batches: []ValuationBatch{{InventoryID: 3, WarehouseName: "主仓", TotalCost: 240}}}, nil
}

func TestHandlerListsBalancesAndTransactions(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	balance := httptest.NewRecorder()
	mux.ServeHTTP(balance, httptest.NewRequest(http.MethodGet, "/inventory/api/?item_code=AL&warehouse_id=2&status=normal", nil))
	if balance.Code != http.StatusOK || !strings.Contains(balance.Body.String(), `"total_quantity":12`) || store.balanceFilter.WarehouseID != 2 || store.balanceFilter.ItemCode != "AL" {
		t.Fatal(balance.Code, balance.Body.String(), store.balanceFilter)
	}

	transaction := httptest.NewRecorder()
	mux.ServeHTTP(transaction, httptest.NewRequest(http.MethodGet, "/inventory/api/transaction/?transaction_type=stock_in&item_code=AL&start_date=2026-07-01&end_date=2026-07-31", nil))
	if transaction.Code != http.StatusOK || !strings.Contains(transaction.Body.String(), `"transaction_code":"IN-001"`) || store.transactionFilter.Type != "stock_in" || store.transactionFilter.StartDate != "2026-07-01" || store.transactionFilter.EndDate != "2026-07-31" {
		t.Fatal(transaction.Code, transaction.Body.String(), store.transactionFilter)
	}
}

func TestHandlerServesLegacyInventoryReports(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	for _, path := range []string{"/inventory/api/report/summary/?warehouse_id=2", "/inventory/api/report/transaction/?transaction_type=stock_in", "/inventory/api/report/valuation/?warehouse_id=2"} {
		r := httptest.NewRecorder()
		mux.ServeHTTP(r, httptest.NewRequest(http.MethodGet, path, nil))
		if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), `"code":0`) {
			t.Fatal(path, r.Code, r.Body.String())
		}
	}
}
