package supplyforecast

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	plans  []Plan
	review Review
	detail Detail
}

func (f *fakeStore) List(context.Context, ListFilter) ([]Plan, error) { return f.plans, nil }
func (f *fakeStore) Get(context.Context, int64) (Detail, error) {
	if f.detail.Plan.ID > 0 {
		return f.detail, nil
	}
	return Detail{Plan: f.plans[0], Snapshots: []Snapshot{}, Results: []Result{}, Reviews: []Review{f.review}}, nil
}
func (f *fakeStore) Create(context.Context, PlanInput, int64) (int64, error) { return 4, nil }
func (f *fakeStore) Update(context.Context, int64, PlanInput) error          { return nil }
func (f *fakeStore) Delete(context.Context, int64) error                     { return nil }
func (f *fakeStore) Run(context.Context, int64, RunInput, int64) (RunOutput, error) {
	return RunOutput{Result: Result{ID: 8, RecommendedQuantity: 160, RiskLevel: RiskHigh}, Review: Review{ID: 9, Status: ReviewPending}}, nil
}
func (f *fakeStore) Review(context.Context, int64, Decision, string, int64) (Review, error) {
	return Review{ID: 9, Status: ReviewApproved}, nil
}

func TestHandlerServesPlanRunAndReviewOnLegacyAndAPIRoutes(t *testing.T) {
	store := &fakeStore{plans: []Plan{{ID: 1, Code: "DFP-001", Name: "耳机预测", PeriodStart: dateOnly("2026-08-01"), PeriodEnd: dateOnly("2026-08-31"), Status: PlanDraft}}, review: Review{ID: 9, Status: ReviewPending}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for _, request := range []struct{ method, path, body string }{
		{http.MethodGet, "/supply-chain/api/forecasts/", ""},
		{http.MethodGet, "/supply-chain/forecast/", ""},
		{http.MethodPost, "/supply-chain/api/forecast-plans/", `{"name":"耳机预测","period_start":"2026-08-01T00:00:00Z","period_end":"2026-08-31T00:00:00Z"}`},
		{http.MethodPut, "/supply-chain/api/forecasts/1/", `{"name":"耳机预测 v2","period_start":"2026-08-01T00:00:00Z","period_end":"2026-08-31T00:00:00Z"}`},
		{http.MethodDelete, "/supply-chain/api/forecasts/1/", ""},
		{http.MethodPost, "/supply-chain/api/forecasts/1/run/", `{"predicted_quantity":300,"avg_daily_demand":7.14,"inventory_quantity":80,"wip_quantity":60,"inbound_quantity":40,"prepared_quantity":20,"manual_adjustment":10}`},
		{http.MethodPost, "/supply-chain/forecast/review/9/", `{"decision":"approve","comment":"可执行"}`},
	} {
		recorder := httptest.NewRecorder()
		req := httptest.NewRequest(request.method, request.path, strings.NewReader(request.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(recorder, req)
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s %s: %d %s", request.method, request.path, recorder.Code, recorder.Body.String())
		}
	}
}

func TestHandlerServesForecastTrendQuestionAndAISummary(t *testing.T) {
	plan := Plan{ID: 1, Name: "耳机预测", ProductID: 8, PeriodStart: dateOnly("2026-08-01"), PeriodEnd: dateOnly("2026-08-31")}
	store := &fakeStore{plans: []Plan{plan}, detail: Detail{Plan: plan, Results: []Result{{ID: 2, PredictedQuantity: 300, RecommendedQuantity: 160, Confidence: 88, RiskLevel: RiskMedium}}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for _, request := range []struct{ method, path, body, want string }{
		{http.MethodGet, "/supply-chain/forecast/trend/?product_id=8", "", "recommended_quantity"},
		{http.MethodPost, "/supply-chain/forecast/1/qa/", `{"question":"建议备料多少"}`, "建议备料量"},
		{http.MethodGet, "/supply-chain/ai/forecast/1/summary/", "", "ai_enabled"},
	} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(request.method, request.path, strings.NewReader(request.body))
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), request.want) {
			t.Fatalf("%s %s: %d %s", request.method, request.path, rec.Code, rec.Body.String())
		}
	}
}

func dateOnly(value string) time.Time { parsed, _ := time.Parse("2006-01-02", value); return parsed }
