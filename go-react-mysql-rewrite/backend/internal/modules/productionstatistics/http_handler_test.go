package productionstatistics

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerStore struct{}

func (handlerStore) Summary(context.Context, Filter) (Summary, error) {
	return Summary{Plans: PlanSummary{Total: 4, Completed: 2}, Production: ProductionSummary{TotalQuantity: 100, CompletedQuantity: 80, QualifiedQuantity: 76}}, nil
}
func (handlerStore) Trend(context.Context, Filter) ([]TrendPoint, error) {
	return []TrendPoint{{Date: "2026-07-01", CompletedCount: 2, CompletedQuantity: 20, QualifiedQuantity: 19, QualityRate: 95}}, nil
}
func (handlerStore) Quality(context.Context, Filter) (QualityStatistics, error) {
	return QualityStatistics{Summary: QualitySummary{TotalChecks: 3, QualifiedChecks: 2, OverallQualityRate: 95}}, nil
}
func (handlerStore) Equipment(context.Context, Filter) ([]EquipmentEfficiency, error) {
	return []EquipmentEfficiency{{EquipmentID: 1, EquipmentName: "数控机床", OEE: 80}}, nil
}
func (handlerStore) Labor(context.Context, Filter) ([]LaborEfficiency, error) {
	return []LaborEfficiency{{UserID: 1, UserName: "张工", CompletedTasks: 2}}, nil
}
func (handlerStore) Cost(context.Context, Filter) (CostAnalysis, error) {
	return CostAnalysis{TotalCost: 1200, UnitCost: 12}, nil
}
func (handlerStore) Delivery(context.Context, Filter) (DeliveryStatistics, error) {
	return DeliveryStatistics{TotalCompleted: 2, OnTimeCount: 1, OnTimeRate: 50}, nil
}

func TestHandlerExposesAllLegacyStatisticsEndpoints(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(handlerStore{}).Register(mux)
	paths := []string{
		"/production/api/statistics/summary/?start_date=2026-07-01&end_date=2026-07-31",
		"/production/api/statistics/trend/?granularity=week",
		"/production/api/statistics/quality/",
		"/production/api/statistics/equipment-efficiency/",
		"/production/api/statistics/labor-efficiency/",
		"/production/api/statistics/cost/",
		"/production/api/statistics/on-time-delivery/",
		"/production/api/statistics/comprehensive-report/",
	}
	for _, path := range paths {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, path, nil))
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s: %d %s", path, recorder.Code, recorder.Body.String())
		}
	}
}

func TestHandlerRejectsInvalidStatisticsDateRange(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(handlerStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/production/api/statistics/summary/?start_date=bad", nil))
	if !strings.Contains(recorder.Body.String(), "统计日期参数错误") {
		t.Fatal(recorder.Body.String())
	}
}
