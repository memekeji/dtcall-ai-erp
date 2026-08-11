package aicore

import (
	"regexp"
	"strings"
)

func Recognize(text string, intents []IntentRule, emotions []EmotionRule, compliance []ComplianceRule) RecognitionResult {
	text = strings.TrimSpace(text)
	result := RecognitionResult{Intent: "AI_CHAT", Confidence: 0.5, Emotion: "neutral", EmotionConfidence: 0.5, MatchedKeywords: []string{}, Compliance: []ComplianceMatch{}}
	for _, rule := range intents {
		if !rule.IsActive {
			continue
		}
		hits := matches(text, rule.Keywords)
		if exampleHit(text, rule.Examples) {
			hits++
		}
		if hits == 0 {
			continue
		}
		score := float64(hits) / float64(max(1, len(rule.Keywords)))
		if score > 1 {
			score = 1
		}
		if score >= result.Confidence {
			result.Intent, result.Confidence, result.MatchedKeywords = rule.IntentType, score, matching(text, rule.Keywords)
		}
	}
	for _, rule := range emotions {
		if !rule.IsActive {
			continue
		}
		hits := matches(text, rule.Keywords)
		if hits == 0 {
			continue
		}
		score := float64(hits) / float64(max(1, len(rule.Keywords)))
		if score >= result.EmotionConfidence {
			result.Emotion, result.EmotionConfidence = rule.EmotionType, score
		}
	}
	for _, rule := range compliance {
		if !rule.IsActive {
			continue
		}
		hit := false
		switch rule.RuleType {
		case "required_content":
			hit = !containsAny(text, splitTerms(rule.Content))
		case "forbidden_content", "warning_content":
			pattern, err := regexp.Compile(rule.Content)
			hit = err == nil && pattern.MatchString(text)
		default:
			hit = containsAny(text, splitTerms(rule.Content))
		}
		if hit {
			result.Compliance = append(result.Compliance, ComplianceMatch{RuleID: rule.ID, RuleType: rule.RuleType, Action: rule.Action, Severity: rule.Severity, Content: rule.Content})
		}
	}
	return result
}
func matching(text string, terms []string) []string {
	found := []string{}
	for _, term := range terms {
		if strings.Contains(strings.ToLower(text), strings.ToLower(strings.TrimSpace(term))) {
			found = append(found, term)
		}
	}
	return found
}
func matches(text string, terms []string) int { return len(matching(text, terms)) }
func exampleHit(text string, examples []string) bool {
	for _, example := range examples {
		if strings.EqualFold(strings.TrimSpace(text), strings.TrimSpace(example)) {
			return true
		}
	}
	return false
}
func splitTerms(value string) []string {
	return strings.FieldsFunc(value, func(r rune) bool { return r == ',' || r == '，' || r == ';' || r == '；' || r == '\n' })
}
func containsAny(text string, terms []string) bool {
	for _, term := range terms {
		if term = strings.TrimSpace(term); term != "" && strings.Contains(strings.ToLower(text), strings.ToLower(term)) {
			return true
		}
	}
	return false
}
func max(a, b int) int {
	if a > b {
		return a
	}
	return b
}
