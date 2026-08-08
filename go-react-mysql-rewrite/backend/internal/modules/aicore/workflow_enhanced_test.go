package aicore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func (agentCenterStore) GetWorkflow(context.Context, string) (Workflow, error) {
	return Workflow{ID: "flow-1", Name: "测试工作流", Status: WorkflowPublished, Nodes: []WorkflowNode{}}, nil
}
func (agentCenterStore) CreateExecution(context.Context, string, ExecutionInput, int64) (Execution, error) {
	return Execution{ID: "exec-1", WorkflowID: "flow-1", Status: ExecutionPending}, nil
}
func (agentCenterStore) ListExecutions(context.Context, string) ([]Execution, error) {
	return []Execution{{ID: "exec-1", WorkflowID: "flow-1", Status: ExecutionCompleted}}, nil
}
func (agentCenterStore) ActionExecution(context.Context, string, string) (Execution, error) {
	return Execution{ID: "exec-1", WorkflowID: "flow-1", Status: ExecutionCompleted}, nil
}

func TestEnhancedWorkflowRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(agentCenterStore{}).Register(mux)
	checks := []struct{ method, path, body, want string }{
		{http.MethodPost, "/ai/workflow/flow-1/enhanced-execute/", `{}`, "execution_id"},
		{http.MethodGet, "/ai/workflow/flow-1/input-fields/", "", "input_fields"},
		{http.MethodPost, "/ai/workflow/flow-1/debug/", `{}`, "session_id"},
		{http.MethodGet, "/ai/workflow/flow-1/monitor/", "", "metrics"},
		{http.MethodGet, "/ai/workflow/flow-1/execution-history/", "", "history"},
		{http.MethodGet, "/ai/workflow/flow-1/permissions/", "", "access_list"},
		{http.MethodGet, "/ai/workflow/flow-1/performance/", "", "analysis"},
	}
	for _, check := range checks {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(check.method, check.path, strings.NewReader(check.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), check.want) {
			t.Fatalf("%s %s: %d %s", check.method, check.path, rec.Code, rec.Body.String())
		}
	}
}
