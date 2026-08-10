package aicore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type agentCenterStore struct{ MySQLStore }

func (agentCenterStore) ListModelConfigs(context.Context) ([]ModelConfig, error) {
	return []ModelConfig{}, nil
}

func (agentCenterStore) ListAgentOperations(context.Context, int64, string) ([]AgentOperation, error) {
	return []AgentOperation{}, nil
}
func (agentCenterStore) CreateAgentOperation(_ context.Context, _ int64, in AgentOperationInput) (AgentOperation, error) {
	return AgentOperation{ID: 7, AgentID: in.AgentID, ActionID: in.ActionID, Status: "executed", CanRollback: true}, nil
}
func (agentCenterStore) RollbackAgentOperation(_ context.Context, _ int64, id int64) (AgentOperation, error) {
	return AgentOperation{ID: id, Status: "rolled_back"}, nil
}

func TestAgentCenterRoutesExposeRegistryExecuteAndRollback(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(agentCenterStore{}).Register(mux)
	for _, item := range []struct{ method, path, body, contains string }{
		{http.MethodGet, "/ai/agent-center/data/", "", "客户跟进智能体"},
		{http.MethodGet, "/ai/agent-center/customer_followup_agent/detail/", "", "create_followup_task"},
		{http.MethodPost, "/ai/agent-center/execute/", `{"agent_id":"customer_followup_agent","action_id":"create_followup_task","params":{"title":"客户回访"}}`, `"executed"`},
		{http.MethodPost, "/ai/agent-center/rollback/", `{"operation_id":7}`, `"rolled_back"`},
	} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), item.contains) {
			t.Fatalf("%s %s: %d %s", item.method, item.path, rec.Code, rec.Body.String())
		}
	}
}
