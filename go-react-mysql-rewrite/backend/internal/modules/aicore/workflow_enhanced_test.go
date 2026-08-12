package aicore

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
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
func (agentCenterStore) CreateWorkflowAuditLog(context.Context, WorkflowAuditLog) error { return nil }
func (agentCenterStore) ListWorkflowAuditLogs(context.Context, int64, string, string, int) ([]WorkflowAuditLog, error) {
	return []WorkflowAuditLog{}, nil
}

type workflowPermissionTestStore struct {
	agentCenterStore
	items []WorkflowPermission
}

type workflowLifecycleStore struct {
	agentCenterStore
	execution Execution
}

func (s *workflowLifecycleStore) CreateExecution(_ context.Context, workflowID string, _ ExecutionInput, actor int64) (Execution, error) {
	s.execution = Execution{ID: "exec-lifecycle", WorkflowID: workflowID, Status: ExecutionPending, CreatedByID: actor}
	return s.execution, nil
}

func (s *workflowLifecycleStore) ActionExecution(_ context.Context, id, action string) (Execution, error) {
	if id != s.execution.ID {
		return Execution{}, context.Canceled
	}
	switch action {
	case "start":
		s.execution.Status = ExecutionRunning
	case "complete":
		s.execution.Status = ExecutionCompleted
	default:
		return Execution{}, context.Canceled
	}
	return s.execution, nil
}

func (s *workflowLifecycleStore) ListExecutions(_ context.Context, workflowID string) ([]Execution, error) {
	if s.execution.ID == "" || s.execution.WorkflowID != workflowID {
		return []Execution{}, nil
	}
	return []Execution{s.execution}, nil
}

type apiKeyPersistenceStore struct {
	agentCenterStore
	items      []APIKey
	created    bool
	revoked    bool
	touched    bool
	executions int
}

func (s *apiKeyPersistenceStore) GetWorkflow(context.Context, string) (Workflow, error) {
	return Workflow{ID: "flow-1", Name: "测试工作流", Status: WorkflowPublished}, nil
}

func (s *apiKeyPersistenceStore) CreateExecution(_ context.Context, workflowID string, _ ExecutionInput, _ int64) (Execution, error) {
	s.executions++
	return Execution{ID: "exec-1", WorkflowID: workflowID, Status: ExecutionPending}, nil
}

func (s *apiKeyPersistenceStore) ListAPIKeys(_ context.Context, userID int64) ([]APIKey, error) {
	items := make([]APIKey, 0, len(s.items))
	for _, item := range s.items {
		if item.UserID == userID {
			items = append(items, item)
		}
	}
	return items, nil
}

func (s *apiKeyPersistenceStore) CreateAPIKey(_ context.Context, item APIKey) (APIKey, error) {
	s.created = true
	s.items = append(s.items, item)
	return item, nil
}

func (s *apiKeyPersistenceStore) RevokeAPIKey(_ context.Context, keyID string, userID int64) error {
	for i := range s.items {
		if s.items[i].KeyID == keyID && s.items[i].UserID == userID {
			s.items[i].IsActive = false
			s.revoked = true
			return nil
		}
	}
	return context.Canceled
}

func (s *apiKeyPersistenceStore) FindAPIKeyByHash(_ context.Context, hash string) (APIKey, error) {
	for _, item := range s.items {
		if item.KeyHash == hash {
			return item, nil
		}
	}
	return APIKey{}, context.Canceled
}

func (s *apiKeyPersistenceStore) TouchAPIKey(_ context.Context, keyID string, usedAt time.Time) error {
	for i := range s.items {
		if s.items[i].KeyID == keyID {
			s.items[i].LastUsedAt = &usedAt
			s.touched = true
			return nil
		}
	}
	return context.Canceled
}

func (*apiKeyPersistenceStore) ListComplianceRules(context.Context) ([]ComplianceRule, error) {
	return []ComplianceRule{}, nil
}

func (s *workflowPermissionTestStore) ListWorkflowPermissions(context.Context, string) ([]WorkflowPermission, error) {
	return append([]WorkflowPermission(nil), s.items...), nil
}
func (s *workflowPermissionTestStore) UpsertWorkflowPermission(_ context.Context, workflowID string, userID int64, role string, grantedBy int64) (WorkflowPermission, error) {
	item := WorkflowPermission{WorkflowID: workflowID, UserID: userID, Role: role, GrantedBy: grantedBy, IsActive: true, UserName: "测试用户"}
	s.items = append(s.items, item)
	return item, nil
}
func (s *workflowPermissionTestStore) DeleteWorkflowPermission(_ context.Context, workflowID string, userID int64) error {
	for i, item := range s.items {
		if item.WorkflowID == workflowID && item.UserID == userID {
			s.items = append(s.items[:i], s.items[i+1:]...)
			return nil
		}
	}
	return context.Canceled
}

func (s *workflowPermissionTestStore) ListWorkflowVariables(context.Context, string) ([]WorkflowVariable, error) {
	return []WorkflowVariable{{ID: 1, WorkflowID: "flow-1", Name: "customer_id", DataType: "number", DefaultValue: float64(0), IsRequired: true}}, nil
}

func TestEnhancedWorkflowRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&workflowPermissionTestStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 1, true })).Register(mux)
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

func TestEnhancedWorkflowExecutionAndDebugStatusReflectPersistedLifecycle(t *testing.T) {
	store := &workflowLifecycleStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, path := range []string{"/ai/workflow/flow-1/enhanced-execute/", "/ai/workflow/flow-1/debug/"} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, path, strings.NewReader(`{}`))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"execution_status":"completed"`) || store.execution.Status != ExecutionCompleted {
			t.Fatalf("%s did not complete persisted execution: %d %s %#v", path, rec.Code, rec.Body.String(), store.execution)
		}
	}

	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/workflow/flow-1/debug/?session_id=debug_exec-lifecycle", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"execution_id":"exec-lifecycle"`) || !strings.Contains(rec.Body.String(), `"status":"completed"`) {
		t.Fatalf("debug status did not read persisted execution: %d %s", rec.Code, rec.Body.String())
	}
}

func TestEnhancedExecuteAuthenticatesScopedAPIKeys(t *testing.T) {
	keyValue := "dk_test_key"
	hash := sha256.Sum256([]byte(keyValue))
	now := time.Now()
	cases := []struct {
		name       string
		key        APIKey
		wantStatus int
		wantRun    bool
	}{
		{name: "valid key", key: APIKey{KeyID: "valid", KeyHash: hex.EncodeToString(hash[:]), UserID: 9, WorkflowIDs: []string{"flow-1"}, Permissions: []string{"execute"}, RateLimit: 2, IsActive: true}, wantStatus: http.StatusOK, wantRun: true},
		{name: "revoked key", key: APIKey{KeyID: "revoked", KeyHash: hex.EncodeToString(hash[:]), UserID: 9, WorkflowIDs: []string{"flow-1"}, Permissions: []string{"execute"}, RateLimit: 2, IsActive: false}, wantStatus: http.StatusUnauthorized},
		{name: "expired key", key: APIKey{KeyID: "expired", KeyHash: hex.EncodeToString(hash[:]), UserID: 9, WorkflowIDs: []string{"flow-1"}, Permissions: []string{"execute"}, RateLimit: 2, ExpiresAt: &now, IsActive: true}, wantStatus: http.StatusUnauthorized},
		{name: "workflow outside scope", key: APIKey{KeyID: "scope", KeyHash: hex.EncodeToString(hash[:]), UserID: 9, WorkflowIDs: []string{"another-flow"}, Permissions: []string{"execute"}, RateLimit: 2, IsActive: true}, wantStatus: http.StatusForbidden},
		{name: "permission denied", key: APIKey{KeyID: "permission", KeyHash: hex.EncodeToString(hash[:]), UserID: 9, WorkflowIDs: []string{"flow-1"}, Permissions: []string{"view"}, RateLimit: 2, IsActive: true}, wantStatus: http.StatusForbidden},
	}
	for _, test := range cases {
		t.Run(test.name, func(t *testing.T) {
			store := &apiKeyPersistenceStore{items: []APIKey{test.key}}
			mux := http.NewServeMux()
			NewHandler(store).Register(mux)
			req := httptest.NewRequest(http.MethodPost, "/ai/workflow/flow-1/enhanced-execute/", strings.NewReader(`{}`))
			req.Header.Set("Authorization", "Bearer "+keyValue)
			rec := httptest.NewRecorder()
			mux.ServeHTTP(rec, req)
			if rec.Code != test.wantStatus || (test.wantRun && (!store.touched || store.executions != 1)) || (!test.wantRun && store.executions != 0) {
				t.Fatalf("status=%d executions=%d touched=%v body=%s", rec.Code, store.executions, store.touched, rec.Body.String())
			}
		})
	}
}

func TestEnhancedExecuteRateLimitsAPIKey(t *testing.T) {
	keyValue := "dk_rate_limited"
	hash := sha256.Sum256([]byte(keyValue))
	store := &apiKeyPersistenceStore{items: []APIKey{{KeyID: "rate", KeyHash: hex.EncodeToString(hash[:]), UserID: 9, WorkflowIDs: []string{"flow-1"}, Permissions: []string{"execute"}, RateLimit: 1, IsActive: true}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	for attempt, wantStatus := range []int{http.StatusOK, http.StatusTooManyRequests} {
		req := httptest.NewRequest(http.MethodPost, "/ai/workflow/flow-1/enhanced-execute/", strings.NewReader(`{}`))
		req.Header.Set("Authorization", "Bearer "+keyValue)
		rec := httptest.NewRecorder()
		mux.ServeHTTP(rec, req)
		if rec.Code != wantStatus {
			t.Fatalf("attempt %d: status=%d body=%s", attempt+1, rec.Code, rec.Body.String())
		}
	}
}

func TestWorkflowPermissionsPersistedResponse(t *testing.T) {
	store := &workflowPermissionTestStore{items: []WorkflowPermission{{WorkflowID: "flow-1", UserID: 7, UserName: "张三", Role: "editor", IsActive: true}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/workflow/flow-1/permissions/", nil))
	body := rec.Body.String()
	if rec.Code != http.StatusOK || !strings.Contains(body, `"role":"editor"`) || !strings.Contains(body, `"edit":true`) {
		t.Fatalf("权限列表未持久化返回: %d %s", rec.Code, body)
	}
	rec = httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/ai/workflow/flow-1/permissions/", strings.NewReader(`{"user_id":8,"role":"viewer"}`))
	req.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"user_id":8`) || len(store.items) != 2 {
		t.Fatalf("授予权限失败: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodDelete, "/ai/workflow/flow-1/permissions/?user_id=8", nil))
	if rec.Code != http.StatusOK || len(store.items) != 1 {
		t.Fatalf("撤销权限失败: %d %s", rec.Code, rec.Body.String())
	}
}

func TestWorkflowParametersResponse(t *testing.T) {
	store := &workflowPermissionTestStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/workflow/flow-1/parameters/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"customer_id"`) || !strings.Contains(rec.Body.String(), `"workflow_name":"测试工作流"`) {
		t.Fatalf("工作流参数返回不完整: %d %s", rec.Code, rec.Body.String())
	}
}

func TestEnhancedServiceCompatibilityRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&apiKeyPersistenceStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/ai/api-keys/", strings.NewReader(`{"workflow_ids":["flow-1"],"permissions":["execute"]}`))
	req.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"key_value":"dk_`) {
		t.Fatalf("创建密钥失败: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/api-keys/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"api_keys"`) || !strings.Contains(rec.Body.String(), `"execute"`) {
		t.Fatalf("密钥列表失败: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/ai/content-security/", strings.NewReader(`{"content":"测试内容"}`)))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"is_safe":true`) {
		t.Fatalf("内容安全检查失败: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/models/list/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"models"`) {
		t.Fatalf("模型列表失败: %d %s", rec.Code, rec.Body.String())
	}
}

func TestAPIKeysUsePersistentStoreAndCanBeRevoked(t *testing.T) {
	store := &apiKeyPersistenceStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/ai/api-keys/", strings.NewReader(`{"workflow_ids":["flow-1"],"permissions":["execute"]}`))
	req.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !store.created || len(store.items) != 1 {
		t.Fatalf("创建API密钥未写入持久化存储: %d %s", rec.Code, rec.Body.String())
	}
	keyID := store.items[0].KeyID
	rec = httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/api-keys/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), keyID) {
		t.Fatalf("API密钥列表未从持久化存储读取: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/ai/api-keys/"+keyID+"/revoke/", nil))
	if rec.Code != http.StatusOK || !store.revoked || store.items[0].IsActive {
		t.Fatalf("API密钥撤销未写入持久化存储: %d %s", rec.Code, rec.Body.String())
	}
}

func TestAPIKeyManagementRequiresLogin(t *testing.T) {
	store := &apiKeyPersistenceStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	requests := []*http.Request{
		httptest.NewRequest(http.MethodGet, "/ai/api-keys/", nil),
		httptest.NewRequest(http.MethodPost, "/ai/api-keys/", strings.NewReader(`{"permissions":["execute"]}`)),
		httptest.NewRequest(http.MethodPost, "/ai/api-keys/key-1/revoke/", nil),
	}
	for _, req := range requests {
		rec := httptest.NewRecorder()
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusUnauthorized {
			t.Fatalf("%s %s returned %d: %s", req.Method, req.URL.Path, rec.Code, rec.Body.String())
		}
	}
}

type contentSecurityStore struct{ agentCenterStore }

func (contentSecurityStore) ListComplianceRules(context.Context) ([]ComplianceRule, error) {
	return []ComplianceRule{{ID: 7, RuleType: "sensitive_word", Content: "机密", Action: "block", Severity: 5, IsActive: true}}, nil
}

func TestContentSecurityUsesActiveComplianceRules(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(contentSecurityStore{}).Register(mux)
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/ai/content-security/", strings.NewReader(`{"content":"包含机密内容"}`))
	req.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"is_safe":false`) || !strings.Contains(rec.Body.String(), `"rule_id":7`) {
		t.Fatalf("内容安全未命中合规规则: %d %s", rec.Code, rec.Body.String())
	}
}
