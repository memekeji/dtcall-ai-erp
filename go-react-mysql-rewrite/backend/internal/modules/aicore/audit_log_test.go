package aicore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type auditLogTestStore struct {
	agentCenterStore
	query      WorkflowAuditLogQuery
	queried    bool
	queryError error
}

func (s *auditLogTestStore) QueryWorkflowAuditLogs(_ context.Context, query WorkflowAuditLogQuery) ([]WorkflowAuditLog, error) {
	s.query = query
	s.queried = true
	if s.queryError != nil {
		return nil, s.queryError
	}
	return []WorkflowAuditLog{{ID: 4, UserID: 7, OperationType: "workflow_execute", ResourceType: "workflow", ResourceID: "flow-1", CreatedAt: "2026-08-11T10:00:00"}}, nil
}

func TestAuditLogsRequireLogin(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&auditLogTestStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/ai/audit-logs/", nil))
	if recorder.Code != http.StatusUnauthorized {
		t.Fatalf("expected unauthenticated request to be rejected, got %d: %s", recorder.Code, recorder.Body.String())
	}
}

func TestAuditLogsScopeRegularUserAndFilterByISOTime(t *testing.T) {
	store := &auditLogTestStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/ai/audit-logs/?resource_type=workflow&resource_id=flow-1&start_time=2026-08-10T00:00:00Z&end_time=2026-08-11T00:00:00Z&limit=25", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "workflow_execute") {
		t.Fatalf("unexpected response: %d %s", recorder.Code, recorder.Body.String())
	}
	start, _ := time.Parse(time.RFC3339, "2026-08-10T00:00:00Z")
	end, _ := time.Parse(time.RFC3339, "2026-08-11T00:00:00Z")
	if !store.queried || store.query.UserID != 7 || store.query.ResourceType != "workflow" || store.query.ResourceID != "flow-1" || store.query.Limit != 25 || store.query.StartTime == nil || !store.query.StartTime.Equal(start) || store.query.EndTime == nil || !store.query.EndTime.Equal(end) {
		t.Fatalf("unexpected audit query: %#v", store.query)
	}
}

func TestAuditLogsPermitConfiguredAdministratorAllScope(t *testing.T) {
	store := &auditLogTestStore{}
	mux := http.NewServeMux()
	NewHandler(store,
		WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true }),
		WithAuditLogAdministrator(func(*http.Request) bool { return true }),
	).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/ai/audit-logs/", nil))
	if recorder.Code != http.StatusOK || !store.queried || store.query.UserID != 0 {
		t.Fatalf("administrator must query every user's logs: code=%d query=%#v body=%s", recorder.Code, store.query, recorder.Body.String())
	}
}

func TestAuditLogsRejectInvalidISOTime(t *testing.T) {
	store := &auditLogTestStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/ai/audit-logs/?start_time=not-a-time", nil))
	if recorder.Code != http.StatusBadRequest || store.queried {
		t.Fatalf("invalid time must not execute a query: code=%d queried=%v body=%s", recorder.Code, store.queried, recorder.Body.String())
	}
}
