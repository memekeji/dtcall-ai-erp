package supplyforecast

import "testing"

func TestBuildResultUsesSupplyGapAndRiskThresholds(t *testing.T) {
	result := BuildResult(Snapshot{ShippedQuantity: 300, InventoryQuantity: 80, WIPQuantity: 60, InboundQuantity: 40, PreparedQuantity: 20, ManualAdjustment: 10}, 300, 50.0/7.0)
	if result.RecommendedQuantity != 160 || result.RiskLevel != RiskHigh {
		t.Fatalf("unexpected forecast result: %#v", result)
	}
	if BuildResult(Snapshot{}, 0, 0).RiskLevel != RiskLow {
		t.Fatal("zero demand must be low risk")
	}
}

func TestReviewTransitionOnlyAllowsPendingReview(t *testing.T) {
	approved, planStatus, ok := ApplyReview(Review{Status: ReviewPending}, DecisionApprove)
	if !ok || approved.Status != ReviewApproved || planStatus != PlanApproved {
		t.Fatalf("approval transition failed: %#v %s %v", approved, planStatus, ok)
	}
	if _, _, ok := ApplyReview(approved, DecisionReject); ok {
		t.Fatal("processed review must not be processed twice")
	}
}
