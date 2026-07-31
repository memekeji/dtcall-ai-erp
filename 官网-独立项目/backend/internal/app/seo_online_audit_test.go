package app

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestAdminSEOAuditRunChecksPublishedWebsitePagesAndPersistsResults(t *testing.T) {
	website := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/":
			_, _ = w.Write([]byte(`<!doctype html><html><head><title>DT 首页</title><meta name="description" content="首页描述"><link rel="canonical" href="/" ></head><body><h1>DT</h1></body></html>`))
		case "/missing-seo":
			_, _ = w.Write([]byte(`<!doctype html><html><head></head><body><p>缺少搜索元数据</p></body></html>`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer website.Close()

	store, err := NewStore(filepath.Join(t.TempDir(), "official-site.json"))
	if err != nil {
		t.Fatalf("create test store: %v", err)
	}
	if err := store.Update(func(data *SiteData) error {
		data.Pages = []Page{
			{ID: 1, Title: "首页", Path: "/", Status: "published"},
			{ID: 2, Title: "缺失页面", Path: "/missing-seo", Status: "published"},
		}
		return nil
	}); err != nil {
		t.Fatalf("seed website data: %v", err)
	}
	store.mu.Lock()
	store.data.Site.Domain = website.URL
	store.mu.Unlock()

	server := &Server{store: store}
	mux := http.NewServeMux()
	server.routes(mux)
	token := "seo-online-audit-token"
	adminSessions.Store(token, AdminSession{Token: token, DisplayName: "SEO 管理员", ExpiresAt: time.Now().Add(time.Hour)})
	t.Cleanup(func() { adminSessions.Delete(token) })

	request := httptest.NewRequest(http.MethodPost, "/api/admin/seo/audit/run", nil)
	request.Header.Set("Authorization", "Bearer "+token)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK {
		t.Fatalf("audit status = %d, body = %s", response.Code, response.Body.String())
	}

	var payload struct {
		Data []seoAuditIssueResponse `json:"data"`
	}
	if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode audit response: %v", err)
	}
	if !containsSEOAuditMessage(payload.Data, "/missing-seo", "缺少页面标题") {
		t.Fatalf("online audit did not report missing title: %#v", payload.Data)
	}
	if !containsSEOAuditMessage(payload.Data, "/missing-seo", "缺少页面描述") {
		t.Fatalf("online audit did not report missing description: %#v", payload.Data)
	}
	persistedBytes, err := json.Marshal(store.Snapshot())
	if err != nil {
		t.Fatalf("encode persisted audit: %v", err)
	}
	var persisted struct {
		SEOAudit   []seoAuditIssueResponse `json:"seoAudit"`
		SEOAuditAt string                  `json:"seoAuditAt"`
	}
	if err := json.Unmarshal(persistedBytes, &persisted); err != nil {
		t.Fatalf("decode persisted audit: %v", err)
	}
	if persisted.SEOAuditAt == "" {
		t.Fatal("online audit timestamp was not persisted")
	}
	if !containsSEOAuditMessage(persisted.SEOAudit, "/missing-seo", "缺少页面标题") {
		t.Fatalf("online audit issues were not persisted: %#v", persisted.SEOAudit)
	}
}

type seoAuditIssueResponse struct {
	Path    string `json:"path"`
	Message string `json:"message"`
}

func containsSEOAuditMessage(issues []seoAuditIssueResponse, path, message string) bool {
	for _, issue := range issues {
		if issue.Path == path && strings.Contains(issue.Message, message) {
			return true
		}
	}
	return false
}
