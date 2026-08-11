package aicore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestRecognizeUsesConfiguredRules(t *testing.T) {
	result := Recognize("我要投诉，太失望了，包含机密", []IntentRule{{IntentType: "complaint", Keywords: []string{"投诉"}, IsActive: true}}, []EmotionRule{{EmotionType: "negative", Keywords: []string{"失望"}, IsActive: true}}, []ComplianceRule{{ID: 7, RuleType: "sensitive_word", Content: "机密", Action: "block", Severity: 5, IsActive: true}})
	if result.Intent != "complaint" || result.Emotion != "negative" || len(result.Compliance) != 1 || result.Compliance[0].RuleID != 7 {
		t.Fatalf("unexpected result: %#v", result)
	}
}

func TestRecognizeUsesRegexForForbiddenAndWarningRules(t *testing.T) {
	result := Recognize("身份证 123456789012345678，存在风险风险", nil, nil, []ComplianceRule{{ID: 1, RuleType: "forbidden_content", Content: `身份证\s*\d{18}`, Action: "block", IsActive: true}, {ID: 2, RuleType: "warning_content", Content: `风险`, Action: "warn", IsActive: true}})
	if len(result.Compliance) != 2 || result.Compliance[0].RuleID != 1 || result.Compliance[1].RuleID != 2 {
		t.Fatalf("unexpected regex matches: %#v", result.Compliance)
	}
}

type intelligenceStore struct{ MySQLStore }

func (intelligenceStore) ListIntentRules(context.Context) ([]IntentRule, error) {
	return []IntentRule{{IntentType: "complaint", Keywords: []string{"投诉"}, IsActive: true}}, nil
}
func (intelligenceStore) ListEmotionRules(context.Context) ([]EmotionRule, error) {
	return []EmotionRule{{EmotionType: "negative", Keywords: []string{"失望"}, IsActive: true}}, nil
}
func (intelligenceStore) ListComplianceRules(context.Context) ([]ComplianceRule, error) {
	return []ComplianceRule{{ID: 9, RuleType: "sensitive_word", Content: "机密", Action: "block", Severity: 5, IsActive: true}}, nil
}
func TestIntentAndStreamEndpoints(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(intelligenceStore{}).Register(mux)
	for _, item := range []struct{ path, body, contains string }{{"/ai/intent/recognize/", `{"text":"我要投诉，非常失望"}`, `"intent":"complaint"`}, {"/ai/chat/stream/", `{"message":"包含机密"}`, "event: done\ndata: [DONE]"}} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, item.path, strings.NewReader(item.body))
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), item.contains) {
			t.Fatalf("%s: %d %s", item.path, rec.Code, rec.Body.String())
		}
	}
}
