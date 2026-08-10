package supplychaincore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct{}

type sourceSyncFakeStore struct {
	fakeStore
	called bool
}

func (s *sourceSyncFakeStore) SyncSources(context.Context, int64) (SourceSyncResult, error) {
	s.called = true
	return SourceSyncResult{ForecastCreated: 1, OutsourceCreated: 2, PRCreated: 3, PriceReviewCreated: 4, Skipped: []string{}}, nil
}

func (fakeStore) Dashboard(context.Context) (Dashboard, error) { return Dashboard{}, nil }
func (fakeStore) ListOutsource(context.Context, ListFilter) ([]OutsourceOrder, error) {
	return []OutsourceOrder{{ID: 1, Code: "OIO-001", Status: OutsourceReady}}, nil
}
func (fakeStore) GetOutsource(context.Context, int64) (OutsourceDetail, error) {
	return OutsourceDetail{Order: OutsourceOrder{ID: 1, Status: OutsourceReady}}, nil
}
func (fakeStore) CreateOutsource(context.Context, OutsourceInput, int64) (int64, error) {
	return 1, nil
}
func (fakeStore) CheckOutsource(context.Context, int64, []OutsourceItem, int64) (OutsourceDetail, error) {
	return OutsourceDetail{Order: OutsourceOrder{ID: 1, Status: OutsourceReady}}, nil
}
func (fakeStore) UpdateOutsourceStatus(context.Context, int64, string, string, int64) (OutsourceOrder, error) {
	return OutsourceOrder{ID: 1, Status: OutsourcePicking}, nil
}
func (fakeStore) ListPR(context.Context, ListFilter) ([]PRTask, error) {
	return []PRTask{{ID: 2, Code: "PRR-001", Status: PRPending}}, nil
}
func (fakeStore) GetPR(context.Context, int64) (PRDetail, error) {
	return PRDetail{Task: PRTask{ID: 2, Status: PRPending}}, nil
}
func (fakeStore) CreatePR(context.Context, PRInput, int64) (int64, error) { return 2, nil }
func (fakeStore) EvaluatePR(context.Context, int64, PRPayload, int64) (PRTask, error) {
	return PRTask{ID: 2, Status: PRAutoApproved}, nil
}
func (fakeStore) ApprovePR(context.Context, int64, string, int64) (PRTask, error) {
	return PRTask{ID: 2, Status: PRDone}, nil
}
func (fakeStore) BatchApprovePR(context.Context, []int64, string, int64) ([]PRTask, error) {
	return []PRTask{{ID: 2, Status: PRDone}}, nil
}
func (fakeStore) ListPrice(context.Context, ListFilter) ([]PriceReviewOrder, error) {
	return []PriceReviewOrder{{ID: 3, Code: "PRC-001", Status: PriceDraft}}, nil
}
func (fakeStore) GetPrice(context.Context, int64) (PriceReviewDetail, error) {
	return PriceReviewDetail{Order: PriceReviewOrder{ID: 3, Status: PriceDraft}}, nil
}
func (fakeStore) CreatePrice(context.Context, PriceReviewInput, int64) (int64, error) { return 3, nil }
func (fakeStore) AnalyzePrice(context.Context, int64, PriceAnalysisInput, int64) (PriceReviewDetail, error) {
	return PriceReviewDetail{Order: PriceReviewOrder{ID: 3, Status: PriceApproved}}, nil
}
func (fakeStore) ParsePriceDocument(context.Context, int64, PriceDocumentInput, int64) (PriceReviewDetail, error) {
	return PriceReviewDetail{Order: PriceReviewOrder{ID: 3, Status: PriceReviewing}}, nil
}
func (fakeStore) ListSamples(context.Context, ListFilter) ([]SampleRequest, error) {
	return []SampleRequest{{ID: 4, Code: "SMP-001", Status: SampleOrdered}}, nil
}
func (fakeStore) GetSample(context.Context, int64) (SampleDetail, error) {
	return SampleDetail{Request: SampleRequest{ID: 4, Status: SampleOrdered}}, nil
}
func (fakeStore) CreateSample(context.Context, SampleInput, int64) (int64, error) { return 4, nil }
func (fakeStore) ReceiveSample(context.Context, int64, SampleReceiptInput, int64) (SampleDetail, error) {
	return SampleDetail{Request: SampleRequest{ID: 4, Status: SamplePickupPending}}, nil
}
func (fakeStore) PickupSample(context.Context, int64, SamplePickupInput, int64) (SampleDetail, error) {
	return SampleDetail{Request: SampleRequest{ID: 4, Status: SamplePickedUp}}, nil
}
func (fakeStore) RemindSample(context.Context, int64, int64) (SampleDetail, error) {
	return SampleDetail{Request: SampleRequest{ID: 4, Status: SamplePickupPending}}, nil
}

type sourceSyncStore struct{ fakeStore }

func (sourceSyncStore) SyncSources(context.Context, int64) (SourceSyncResult, error) {
	return SourceSyncResult{ForecastCreated: 2, OutsourceCreated: 1, PRCreated: 3, PriceReviewCreated: 4}, nil
}

func TestSupplyChainSourceSyncReturnsCreatedCounters(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(sourceSyncStore{}).Register(mux)
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/supply-chain/source-sync/", nil)
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"forecast_created":2`) || !strings.Contains(rec.Body.String(), `"price_review_created":4`) {
		t.Fatalf("unexpected source sync response: %d %s", rec.Code, rec.Body.String())
	}
}

type inventoryStore struct{ fakeStore }

func (inventoryStore) InventoryAnalysis(context.Context) (InventoryAnalysisResult, error) {
	return InventoryAnalysisResult{HighRiskCount: 1, MediumRiskCount: 2, TotalItems: 3, RiskRows: []InventoryRiskRow{{ItemCode: "MAT-001", ItemName: "铝板", RiskLevel: "high", Status: "低于安全库存"}}}, nil
}

func TestSupplyChainInventoryAnalysisReturnsRiskRows(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(inventoryStore{}).Register(mux)
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodGet, "/supply-chain/api/inventory-analysis/", nil)
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"high_risk_count":1`) || !strings.Contains(rec.Body.String(), `"item_name":"铝板"`) {
		t.Fatalf("unexpected inventory response: %d %s", rec.Code, rec.Body.String())
	}
}

func TestHandlerServesSupplyChainOperationsOnLegacyAndAPIRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(fakeStore{}).Register(mux)
	for _, test := range []struct{ method, path, body string }{
		{http.MethodGet, "/supply-chain/api/dashboard/", ""},
		{http.MethodGet, "/supply-chain/source-sync/", ""},
		{http.MethodGet, "/supply-chain/inventory-analysis/", ""},
		{http.MethodGet, "/supply-chain/outsource/", ""},
		{http.MethodPost, "/supply-chain/outsource/generate-from-plan/", `{"quantity":10,"items":[]}`},
		{http.MethodPost, "/supply-chain/api/outsource/", `{"quantity":10,"items":[{"material_name":"芯片","required_quantity":10,"available_quantity":10}]}`},
		{http.MethodPost, "/supply-chain/outsource/1/check/", `{"items":[{"material_name":"芯片","required_quantity":10,"available_quantity":10}]}`},
		{http.MethodPost, "/supply-chain/api/outsource/1/status/", `{"action":"start_picking"}`},
		{http.MethodPost, "/supply-chain/pr-review/2/evaluate/", `{"payload":{"urgent":true}}`},
		{http.MethodPost, "/supply-chain/api/pr-review/2/approve/", `{"note":"放行"}`},
		{http.MethodPost, "/supply-chain/price-review/3/parse-document/", `{"file_name":"quote.txt","raw_text":"原材料: 80"}`},
		{http.MethodPost, "/supply-chain/api/price-review/3/analyze/", `{"market_price":100,"target_price":100}`},
		{http.MethodGet, "/supply-chain/price-review/report/", ""},
		{http.MethodPost, "/supply-chain/sample/4/receive/", `{"received_quantity":2,"location":"研发仓"}`},
		{http.MethodPost, "/supply-chain/api/sample/4/pickup/", `{"note":"已领取"}`},
		{http.MethodPost, "/supply-chain/sample/4/remind/", "{}"},
		{http.MethodGet, "/supply-chain/sample/statistics/", ""},
		{http.MethodGet, "/supply-chain/ai/pr-review/2/summary/", ""},
		{http.MethodGet, "/supply-chain/ai/price-review/3/summary/", ""},
		{http.MethodPost, "/supply-chain/ai/dashboard/refresh/", "{}"},
	} {
		recorder := httptest.NewRecorder()
		req := httptest.NewRequest(test.method, test.path, strings.NewReader(test.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(recorder, req)
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s %s: %d %s", test.method, test.path, recorder.Code, recorder.Body.String())
		}
	}
}

func TestSourceSyncInvokesLiveStoreAndReturnsCounters(t *testing.T) {
	store := &sourceSyncFakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/supply-chain/source-sync/", nil)
	mux.ServeHTTP(recorder, req)
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"forecast_created":1`) {
		t.Fatalf("unexpected source sync response: %d %s", recorder.Code, recorder.Body.String())
	}
	if !store.called {
		t.Fatal("source sync store was not called")
	}
}
