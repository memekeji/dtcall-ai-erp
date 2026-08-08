package aicore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type salesActionStore struct{ MySQLStore }

func (salesActionStore) ListSalesStrategies(context.Context) ([]SalesStrategy, error) {
	return []SalesStrategy{{ID: 1, Name: "顾问式销售", StrategyType: "spin", IsActive: true}}, nil
}
func (salesActionStore) CreateSalesStrategy(_ context.Context, in SalesStrategyInput) (SalesStrategy, error) {
	return SalesStrategy{ID: 2, Name: in.Name, StrategyType: in.StrategyType, IsActive: true}, nil
}
func (salesActionStore) ListActionTriggers(context.Context) ([]ActionTrigger, error) {
	return []ActionTrigger{{ID: 3, Name: "发送消息", ActionType: "send_message", IsActive: true}}, nil
}
func (salesActionStore) CreateActionTrigger(_ context.Context, in ActionTriggerInput) (ActionTrigger, error) {
	return ActionTrigger{ID: 4, Name: in.Name, ActionType: in.ActionType, IsActive: true}, nil
}
func TestSalesStrategyAndActionTriggerRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(salesActionStore{}).Register(mux)
	for _, item := range []struct{ method, path, body, contains string }{{http.MethodGet, "/ai/api/sales-strategies/", "", "顾问式销售"}, {http.MethodPost, "/ai/api/sales-strategies/", `{"name":"新策略","strategy_type":"spin","config":{}}`, `"code":0`}, {http.MethodGet, "/ai/api/action-triggers/", "", "发送消息"}, {http.MethodPost, "/ai/api/action-triggers/", `{"name":"通知","action_type":"send_message","conditions":{},"config":{}}`, `"code":0`}} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), item.contains) {
			t.Fatalf("%s %s: %d %s", item.method, item.path, rec.Code, rec.Body.String())
		}
	}
}
func TestSalesAndTriggerValidation(t *testing.T) {
	if ValidSalesStrategy(SalesStrategyInput{Name: "", StrategyType: "spin"}) == nil {
		t.Fatal("expected sales strategy validation")
	}
	if ValidActionTrigger(ActionTriggerInput{Name: "通知", ActionType: ""}) == nil {
		t.Fatal("expected trigger validation")
	}
}
