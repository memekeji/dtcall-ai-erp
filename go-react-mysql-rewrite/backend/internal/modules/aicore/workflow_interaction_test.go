package aicore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type workflowInteractionStore struct{ MySQLStore }

func (workflowInteractionStore) ListWorkflowInteractions(context.Context, WorkflowInteractionFilter) ([]WorkflowInteraction, error) {
	return []WorkflowInteraction{{ID: "interaction-1", WorkflowExecutionID: "execution-1", InteractionType: "approval", Title: "发布审批", Description: "请确认发布", Status: "pending", Priority: "normal", InputSchema: map[string]any{"fields": []any{}}, Timeout: 3600}}, nil
}
func (workflowInteractionStore) GetWorkflowInteraction(context.Context, string) (WorkflowInteraction, error) {
	return WorkflowInteraction{ID: "interaction-1", WorkflowExecutionID: "execution-1", InteractionType: "approval", Title: "发布审批", Description: "请确认发布", Status: "pending", Priority: "normal", InputSchema: map[string]any{"fields": []any{}}, Timeout: 3600}, nil
}
func (workflowInteractionStore) CompleteWorkflowInteraction(_ context.Context, id string, in WorkflowInteractionCompleteInput, actor int64) (WorkflowInteraction, error) {
	return WorkflowInteraction{ID: id, Status: "completed", Result: in.Result, HandlerID: actor, RespondedAt: "2026-08-08 10:00:00"}, nil
}
func (workflowInteractionStore) CancelWorkflowInteraction(_ context.Context, id, _ string, actor int64) (WorkflowInteraction, error) {
	return WorkflowInteraction{ID: id, Status: "cancelled", HandlerID: actor}, nil
}
func (workflowInteractionStore) ListPendingWorkflowInteractions(context.Context, int64, string) ([]WorkflowInteraction, error) {
	return []WorkflowInteraction{{ID: "interaction-1", WorkflowExecutionID: "execution-1", InteractionType: "approval", Title: "发布审批", Status: "pending", Priority: "normal", Timeout: 3600}}, nil
}
func (workflowInteractionStore) ListWorkflowInteractionTemplates(context.Context) ([]WorkflowInteractionTemplate, error) {
	return []WorkflowInteractionTemplate{{ID: "template-1", Name: "审批模板", InteractionType: "approval", DefaultTitle: "审批", DefaultTimeout: 3600, InputSchema: map[string]any{}}}, nil
}
func (workflowInteractionStore) CreateWorkflowInteractionFromTemplate(_ context.Context, in WorkflowInteractionTemplateApplyInput, actor int64) (WorkflowInteraction, error) {
	return WorkflowInteraction{ID: "interaction-2", WorkflowExecutionID: in.WorkflowExecutionID, Title: "审批", InputSchema: map[string]any{}, RequesterID: actor}, nil
}
func (workflowInteractionStore) ListWorkflowCheckpoints(context.Context, string) ([]WorkflowCheckpoint, error) {
	return []WorkflowCheckpoint{{ID: "checkpoint-1", WorkflowExecutionID: "execution-1", CheckpointType: "manual", Name: "手工保存", CreatedAt: "2026-08-08 10:00:00"}}, nil
}
func (workflowInteractionStore) CreateWorkflowCheckpoint(_ context.Context, executionID string, in WorkflowCheckpointInput) (WorkflowCheckpoint, error) {
	return WorkflowCheckpoint{ID: "checkpoint-2", WorkflowExecutionID: executionID, CheckpointType: in.CheckpointType, Name: in.Name}, nil
}
func (workflowInteractionStore) RestoreWorkflowCheckpoint(context.Context, string) (WorkflowCheckpointRestore, error) {
	return WorkflowCheckpointRestore{ContextData: map[string]any{"step": 2}, NodeStates: map[string]any{"node-1": "done"}}, nil
}

func TestWorkflowInteractionRoutesExposePythonParityEndpoints(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(workflowInteractionStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	for _, item := range []struct{ method, path, body, contains string }{
		{http.MethodGet, "/ai/workflow/interaction/list/", "", "发布审批"},
		{http.MethodGet, "/ai/workflow/interaction/interaction-1/", "", "请确认发布"},
		{http.MethodPost, "/ai/workflow/interaction/interaction-1/complete/", `{"input_data":{"approved":true},"result":{"approved":true},"comment":"可以"}`, `"completed"`},
		{http.MethodPost, "/ai/workflow/interaction/interaction-1/cancel/", `{"reason":"取消"}`, `"cancelled"`},
		{http.MethodGet, "/ai/workflow/interaction/pending/?execution_id=execution-1", "", `"total":1`},
		{http.MethodGet, "/ai/workflow/interaction/interaction-1/schema/", "", `"fields"`},
		{http.MethodGet, "/ai/workflow/interaction/template/list/", "", "审批模板"},
		{http.MethodPost, "/ai/workflow/interaction/template/create/", `{"template_id":"template-1","workflow_execution_id":"execution-1"}`, "interaction-2"},
		{http.MethodGet, "/ai/workflow/execution/execution-1/checkpoint/", "", "手工保存"},
		{http.MethodPost, "/ai/workflow/execution/execution-1/checkpoint/", `{"type":"manual","name":"手工保存","description":"验证点"}`, "checkpoint-2"},
		{http.MethodPost, "/ai/workflow/checkpoint/checkpoint-1/restore/", "{}", `"step":2`},
		{http.MethodGet, "/ai/workflow/execution/execution-1/interactions/", "", `"total":1`},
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

func TestWorkflowInteractionNotificationSSEReportsPendingInteractions(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(workflowInteractionStore{}).Register(mux)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodGet, "/ai/workflow/interaction/notifications/", nil).WithContext(ctx)
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || rec.Header().Get("Content-Type") != "text/event-stream" || !strings.Contains(rec.Body.String(), "new_interaction") {
		t.Fatalf("unexpected SSE response: %d %q %s", rec.Code, rec.Header().Get("Content-Type"), rec.Body.String())
	}
}
