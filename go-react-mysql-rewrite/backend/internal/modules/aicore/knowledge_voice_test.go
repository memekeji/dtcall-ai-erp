package aicore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type knowledgeVoiceStore struct{ MySQLStore }

func (knowledgeVoiceStore) SearchKnowledge(context.Context, KnowledgeSearchInput) ([]KnowledgeSearchResult, error) {
	return []KnowledgeSearchResult{{Item: KnowledgeItem{ID: 1, Title: "报价流程", Content: "客户报价审批流程", Status: "published"}, Score: 2, Highlights: []string{"客户报价审批流程"}}}, nil
}
func TestKnowledgeSearchAndUnavailableVoiceEndpoints(t *testing.T) {
	t.Setenv("DTCALL_STT_COMMAND", "")
	t.Setenv("DTCALL_TTS_COMMAND", "")
	mux := http.NewServeMux()
	NewHandler(knowledgeVoiceStore{}).Register(mux)
	for _, item := range []struct {
		path, body string
		want       int
	}{{"/ai/knowledge/search/", `{"query":"报价"}`, http.StatusOK}, {"/ai/voice/tts/", `{"text":"测试播报"}`, http.StatusServiceUnavailable}} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, item.path, strings.NewReader(item.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(rec, req)
		if rec.Code != item.want {
			t.Fatalf("%s got %d: %s", item.path, rec.Code, rec.Body.String())
		}
	}
}
func TestKnowledgeHighlights(t *testing.T) {
	items := knowledgeHighlights(KnowledgeItem{Title: "采购", Content: "报价审批规则"}, "报价")
	if len(items) != 1 || !strings.Contains(items[0], "报价") {
		t.Fatalf("highlights: %#v", items)
	}
}
