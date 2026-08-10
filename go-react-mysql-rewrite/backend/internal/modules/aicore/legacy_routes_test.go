package aicore

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type legacyRouteStore struct{ agentCenterStore }

func (legacyRouteStore) ListModelConfigs(context.Context) ([]ModelConfig, error) {
	return []ModelConfig{{ID: 12, Name: "本地模型", APIBase: "https://api.example/v1", ModelNames: []string{"gpt-test"}, IsActive: true, IsDefault: true}}, nil
}

func (legacyRouteStore) ListWorkflows(context.Context) ([]Workflow, error) {
	return []Workflow{{ID: "flow-1", Name: "测试工作流", Status: WorkflowPublished}}, nil
}

func (legacyRouteStore) ActionOperationConfirmation(context.Context, int64, string, int64) (OperationConfirmation, error) {
	return OperationConfirmation{}, errors.New("操作不存在")
}

func (legacyRouteStore) ListChats(context.Context, int64) ([]Chat, error) {
	return []Chat{{ID: 4, Title: "报价讨论"}}, nil
}

func (legacyRouteStore) ListKnowledgeBases(context.Context) ([]KnowledgeBase, error) {
	return []KnowledgeBase{{ID: 5, Name: "销售知识", Description: "已发布", Status: "published"}}, nil
}

func (legacyRouteStore) DeleteChat(context.Context, int64, int64) error { return nil }

func TestLegacyModelRoutesExposeDetailValidationAndProviders(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(legacyRouteStore{}).Register(mux)
	for _, check := range []struct{ method, path, contains string }{
		{http.MethodGet, "/ai/model-config/detail/12/", `"gpt-test"`},
		{http.MethodPost, "/ai/model-config/validate/12/", `"status":"success"`},
		{http.MethodGet, "/ai/config/models/12/validate/", `"provider"`},
		{http.MethodGet, "/ai/model-config/providers/", `"providers"`},
		{http.MethodGet, "/ai/model-config/list/api/", `"total":1`},
	} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(check.method, check.path, nil)
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), check.contains) {
			t.Fatalf("%s %s: %d %s", check.method, check.path, rec.Code, rec.Body.String())
		}
	}
}

func TestLegacyNodeSchemaAndFileParsingRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(legacyRouteStore{}).Register(mux)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/workflow/nodes/ai_generation/schema/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"node_type":"ai_generation"`) {
		t.Fatalf("节点 schema 未兼容: %d %s", rec.Code, rec.Body.String())
	}

	body := strings.NewReader("--test\r\nContent-Disposition: form-data; name=\"file\"; filename=\"note.txt\"\r\nContent-Type: text/plain\r\n\r\n转化验收内容\r\n--test--\r\n")
	rec = httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/ai/parse-file-content/", body)
	req.Header.Set("Content-Type", "multipart/form-data; boundary=test")
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), "转化验收内容") {
		t.Fatalf("文本文件解析未兼容: %d %s", rec.Code, rec.Body.String())
	}
}

func TestLegacyWorkflowTaskAndOperationRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(legacyRouteStore{}).Register(mux)
	for _, check := range []struct{ method, path, body, contains string }{
		{http.MethodGet, "/ai/workflow/detail/flow-1/", "", `"flow-1"`},
		{http.MethodPost, "/ai/workflow/flow-1/run/", `{}`, `"execution_id":"exec-1"`},
		{http.MethodGet, "/ai/tasks/", "", `"stats"`},
		{http.MethodPost, "/ai/operation/confirm/", `{"operation_id":1}`, `"success":false`},
	} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(check.method, check.path, strings.NewReader(check.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), check.contains) {
			t.Fatalf("%s %s: %d %s", check.method, check.path, rec.Code, rec.Body.String())
		}
	}
}

func TestLegacyChatAndKnowledgeDynamicListRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(legacyRouteStore{}).Register(mux)
	for _, check := range []struct{ path, contains string }{
		{"/ai/chat/", "报价讨论"},
		{"/ai/knowledge-base/list/api/", `"title":"销售知识"`},
	} {
		rec := httptest.NewRecorder()
		mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, check.path, nil))
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), check.contains) {
			t.Fatalf("GET %s: %d %s", check.path, rec.Code, rec.Body.String())
		}
	}
}

func TestModelRuntimeListUsesActiveConfiguredModels(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(legacyRouteStore{}).Register(mux)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/ai/models/list/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"model_name":"gpt-test"`) {
		t.Fatalf("模型运行时列表未返回已启用配置: %d %s", rec.Code, rec.Body.String())
	}
}

func TestLegacyChatDeleteRoute(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(legacyRouteStore{}).Register(mux)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/ai/chat/4/delete/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"deleted":true`) {
		t.Fatalf("聊天删除旧路由未兼容: %d %s", rec.Code, rec.Body.String())
	}
}
