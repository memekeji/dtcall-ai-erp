// Package supplyforecast implements the demand forecast and material preparation review workflow.
package supplyforecast

import (
	"context"
	"math"
	"time"
)

const (
	PlanDraft       = "draft"
	PlanRunning     = "running"
	PlanGenerated   = "generated"
	PlanReviewing   = "reviewing"
	PlanApproved    = "approved"
	PlanRejected    = "rejected"
	PlanArchived    = "archived"
	ReviewPending   = "pending"
	ReviewApproved  = "approved"
	ReviewRejected  = "rejected"
	RiskHigh        = "high"
	RiskMedium      = "medium"
	RiskLow         = "low"
	RiskUnknown     = "unknown"
	DecisionApprove = "approve"
	DecisionReject  = "reject"
)

type Plan struct {
	ID          int64     `json:"id"`
	Name        string    `json:"name"`
	Code        string    `json:"code"`
	ProductID   int64     `json:"product_id"`
	ProductName string    `json:"product_name"`
	PeriodStart time.Time `json:"period_start"`
	PeriodEnd   time.Time `json:"period_end"`
	Version     string    `json:"version"`
	Status      string    `json:"status"`
	Summary     string    `json:"summary"`
	SourceType  string    `json:"source_type"`
	SourceID    int64     `json:"source_id"`
	SourceCode  string    `json:"source_code"`
	CreatedByID int64     `json:"created_by_id"`
	CreateTime  time.Time `json:"create_time"`
	UpdateTime  time.Time `json:"update_time"`
}
type PlanInput struct {
	Name        string    `json:"name"`
	ProductID   int64     `json:"product_id"`
	PeriodStart time.Time `json:"period_start"`
	PeriodEnd   time.Time `json:"period_end"`
	Version     string    `json:"version"`
	Summary     string    `json:"summary"`
	SourceType  string    `json:"source_type"`
	SourceID    int64     `json:"source_id"`
	SourceCode  string    `json:"source_code"`
}
type Snapshot struct {
	ID                int64     `json:"id"`
	ForecastPlanID    int64     `json:"forecast_plan_id"`
	ProductID         int64     `json:"product_id"`
	ShippedQuantity   float64   `json:"shipped_quantity"`
	InventoryQuantity float64   `json:"inventory_quantity"`
	WIPQuantity       float64   `json:"wip_quantity"`
	InboundQuantity   float64   `json:"inbound_quantity"`
	PreparedQuantity  float64   `json:"prepared_quantity"`
	ManualAdjustment  float64   `json:"manual_adjustment"`
	Notes             string    `json:"notes"`
	CreateTime        time.Time `json:"create_time"`
}
type Result struct {
	ID                  int64     `json:"id"`
	ForecastPlanID      int64     `json:"forecast_plan_id"`
	PredictedQuantity   float64   `json:"predicted_quantity"`
	SafetyStock         float64   `json:"safety_stock"`
	RecommendedQuantity float64   `json:"recommended_quantity"`
	Confidence          float64   `json:"confidence"`
	RiskLevel           string    `json:"risk_level"`
	Summary             string    `json:"summary"`
	CreateTime          time.Time `json:"create_time"`
}
type Review struct {
	ID               int64     `json:"id"`
	ForecastResultID int64     `json:"forecast_result_id"`
	ForecastPlanID   int64     `json:"forecast_plan_id"`
	Code             string    `json:"code"`
	Status           string    `json:"status"`
	Comment          string    `json:"comment"`
	ReviewerID       int64     `json:"reviewer_id"`
	CreateTime       time.Time `json:"create_time"`
	UpdateTime       time.Time `json:"update_time"`
}
type Detail struct {
	Plan      Plan       `json:"plan"`
	Snapshots []Snapshot `json:"snapshots"`
	Results   []Result   `json:"results"`
	Reviews   []Review   `json:"reviews"`
}
type ListFilter struct {
	Search string
	Status string
}
type RunInput struct {
	ShippedQuantity   float64 `json:"shipped_quantity"`
	InventoryQuantity float64 `json:"inventory_quantity"`
	WIPQuantity       float64 `json:"wip_quantity"`
	InboundQuantity   float64 `json:"inbound_quantity"`
	PreparedQuantity  float64 `json:"prepared_quantity"`
	ManualAdjustment  float64 `json:"manual_adjustment"`
	PredictedQuantity float64 `json:"predicted_quantity"`
	AvgDailyDemand    float64 `json:"avg_daily_demand"`
	ActualQuantity    float64 `json:"actual_quantity"`
	Notes             string  `json:"notes"`
}
type RunOutput struct {
	Snapshot Snapshot `json:"snapshot"`
	Result   Result   `json:"result"`
	Review   Review   `json:"review"`
}
type Decision string
type Store interface {
	List(context.Context, ListFilter) ([]Plan, error)
	Get(context.Context, int64) (Detail, error)
	Create(context.Context, PlanInput, int64) (int64, error)
	Update(context.Context, int64, PlanInput) error
	Delete(context.Context, int64) error
	Run(context.Context, int64, RunInput, int64) (RunOutput, error)
	Review(context.Context, int64, Decision, string, int64) (Review, error)
}

func BuildResult(snapshot Snapshot, predicted, avgDailyDemand float64) Result {
	safety := money(nonnegative(avgDailyDemand) * 7)
	recommended := money(math.Max(0, nonnegative(predicted)+safety+snapshot.ManualAdjustment-snapshot.InventoryQuantity-snapshot.WIPQuantity-snapshot.InboundQuantity-snapshot.PreparedQuantity))
	risk := RiskLow
	if predicted > 0 {
		ratio := recommended / predicted
		if ratio >= .5 {
			risk = RiskHigh
		} else if ratio >= .2 {
			risk = RiskMedium
		}
	}
	return Result{PredictedQuantity: money(nonnegative(predicted)), SafetyStock: safety, RecommendedQuantity: recommended, Confidence: confidence(predicted, snapshot.ShippedQuantity), RiskLevel: risk, Summary: "基于出货、库存、在制、在途与备料生成建议备料量"}
}
func ApplyReview(review Review, decision Decision) (Review, string, bool) {
	if review.Status != ReviewPending {
		return review, "", false
	}
	if decision == DecisionApprove {
		review.Status = ReviewApproved
		return review, PlanApproved, true
	}
	if decision == DecisionReject {
		review.Status = ReviewRejected
		return review, PlanRejected, true
	}
	return review, "", false
}
func ValidPlanInput(input PlanInput) bool {
	return input.Name != "" && !input.PeriodStart.IsZero() && !input.PeriodEnd.IsZero() && !input.PeriodStart.After(input.PeriodEnd) && input.ProductID >= 0 && input.SourceID >= 0
}
func ValidRunInput(input RunInput) bool {
	return input.PredictedQuantity >= 0 && input.AvgDailyDemand >= 0 && input.ShippedQuantity >= 0 && input.InventoryQuantity >= 0 && input.WIPQuantity >= 0 && input.InboundQuantity >= 0 && input.PreparedQuantity >= 0
}
func money(value float64) float64 { return math.Round(value*100) / 100 }
func nonnegative(value float64) float64 {
	if value < 0 {
		return 0
	}
	return value
}
func confidence(predicted, actual float64) float64 {
	if actual <= 0 {
		return 80
	}
	return money(math.Max(0, (1-math.Abs(actual-predicted)/actual)*100))
}
