package supplychaincore

import "testing"

func TestEvaluatePRPayloadUsesHighestPriorityRule(t *testing.T) {
	result := EvaluatePRPayload(map[string]any{"urgent": true}, []PRRule{
		{Code: "R-2", Priority: 20, Active: true, Condition: map[string]any{"urgent": true}, RecommendedAction: PRActionApprove},
		{Code: "R-1", Priority: 10, Active: true, Condition: map[string]any{"urgent": true}, RecommendedAction: PRActionManual},
	})
	if result.Status != PRManualReview || result.RecommendedAction != PRActionManual || len(result.MatchedRules) != 2 || result.MatchedRules[0].Code != "R-1" {
		t.Fatalf("unexpected PR evaluation: %#v", result)
	}
}

func TestBuildPriceConclusionFlagsBenchmarkAndComponentExceptions(t *testing.T) {
	result := BuildPriceConclusion(130, []PriceComponent{{ComponentName: "原材料", Amount: 80, ReferenceAmount: 60}}, []float64{100, 110}, 100, 105, .1)
	if result.Result != PriceException || result.RiskLevel != RiskHigh || len(result.AbnormalItems) != 1 {
		t.Fatalf("unexpected price conclusion: %#v", result)
	}
}

func TestOutsourceAndSampleTransitionsRejectInvalidStates(t *testing.T) {
	if _, ok := NextOutsourceStatus(OutsourceDraft, "issue"); ok {
		t.Fatal("draft outsource order must not issue before completeness check")
	}
	if _, ok := NextSampleStatus(SampleDraft, "pickup"); ok {
		t.Fatal("draft sample must not be picked up before receipt")
	}
	if status, ok := NextOutsourceStatus(OutsourceReady, "start_picking"); !ok || status != OutsourcePicking {
		t.Fatalf("expected ready order to start picking, got %q %v", status, ok)
	}
}
