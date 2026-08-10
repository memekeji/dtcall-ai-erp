// Package supplychaincore implements outsource issue, PR review, price review and sample workflows.
package supplychaincore

import (
	"context"
	"fmt"
	"math"
	"sort"
	"strings"
	"time"
)

const (
	OutsourceDraft      = "draft"
	OutsourceChecking   = "checking"
	OutsourceShortage   = "shortage"
	OutsourceReady      = "ready"
	OutsourcePicking    = "picking"
	OutsourceIssued     = "issued"
	OutsourceNotified   = "notified"
	OutsourceClosed     = "closed"
	PRPending           = "pending"
	PRRuleMatched       = "rule_matched"
	PRAutoApproved      = "auto_approved"
	PRManualReview      = "manual_review"
	PRDone              = "done"
	PRRejected          = "rejected"
	PRActionFilter      = "filter"
	PRActionManual      = "manual_review"
	PRActionApprove     = "approve"
	PRActionUrgent      = "urgent_approve"
	PriceDraft          = "draft"
	PriceParsing        = "parsing"
	PriceBreakdown      = "breakdown"
	PriceReviewing      = "reviewing"
	PriceException      = "exception"
	PriceApproved       = "approved"
	SampleDraft         = "draft"
	SampleOrdered       = "ordered"
	SampleReceived      = "received"
	SamplePickupPending = "pickup_pending"
	SamplePickedUp      = "picked_up"
	SampleClosed        = "closed"
	RiskHigh            = "high"
	RiskMedium          = "medium"
	RiskLow             = "low"
	RiskUnknown         = "unknown"
)

type ListFilter struct {
	Search   string
	Status   string
	Abnormal string
}
type Dashboard struct {
	OutsourceShortageCount   int `json:"outsource_shortage_count"`
	PRManualReviewCount      int `json:"pr_manual_review_count"`
	PriceExceptionCount      int `json:"price_exception_count"`
	SamplePickupPendingCount int `json:"sample_pending_pickup_count"`
}
type OutsourceOrder struct {
	ID               int64     `json:"id"`
	Code             string    `json:"code"`
	ProductID        int64     `json:"product_id"`
	ProductName      string    `json:"product_name"`
	SupplierID       int64     `json:"supplier_id"`
	SupplierName     string    `json:"supplier_name"`
	ProductionPlanID int64     `json:"production_plan_id"`
	Quantity         float64   `json:"quantity"`
	Status           string    `json:"status"`
	SourceType       string    `json:"source_type"`
	SourceID         int64     `json:"source_id"`
	SourceCode       string    `json:"source_code"`
	CreatedByID      int64     `json:"created_by_id"`
	CreateTime       time.Time `json:"create_time"`
	UpdateTime       time.Time `json:"update_time"`
}
type OutsourceItem struct {
	ID                int64   `json:"id"`
	IssueOrderID      int64   `json:"issue_order_id"`
	MaterialName      string  `json:"material_name"`
	MaterialCode      string  `json:"material_code"`
	Specification     string  `json:"specification"`
	RequiredQuantity  float64 `json:"required_quantity"`
	AvailableQuantity float64 `json:"available_quantity"`
	IssuedQuantity    float64 `json:"issued_quantity"`
	Status            string  `json:"status"`
	Remark            string  `json:"remark"`
}
type OutsourceLog struct {
	ID         int64     `json:"id"`
	FromStatus string    `json:"from_status"`
	ToStatus   string    `json:"to_status"`
	Message    string    `json:"message"`
	OperatorID int64     `json:"operator_id"`
	CreateTime time.Time `json:"create_time"`
}
type OutsourceDetail struct {
	Order   OutsourceOrder  `json:"order"`
	Items   []OutsourceItem `json:"items"`
	Logs    []OutsourceLog  `json:"status_logs"`
	Summary string          `json:"summary"`
}
type OutsourceInput struct {
	ProductID        int64           `json:"product_id"`
	SupplierID       int64           `json:"supplier_id"`
	ProductionPlanID int64           `json:"production_plan_id"`
	Quantity         float64         `json:"quantity"`
	SourceType       string          `json:"source_type"`
	SourceID         int64           `json:"source_id"`
	SourceCode       string          `json:"source_code"`
	Items            []OutsourceItem `json:"items"`
}
type PRRule struct {
	ID                int64          `json:"id"`
	Name              string         `json:"name"`
	Code              string         `json:"code"`
	Condition         map[string]any `json:"condition_json"`
	RecommendedAction string         `json:"recommended_action"`
	Priority          int            `json:"priority"`
	Active            bool           `json:"is_active"`
}
type PREvidence struct {
	ID     int64  `json:"id"`
	Label  string `json:"label"`
	Value  string `json:"value"`
	RuleID int64  `json:"rule_id"`
}
type PRTask struct {
	ID                int64          `json:"id"`
	Code              string         `json:"code"`
	Title             string         `json:"title"`
	SourceType        string         `json:"source_type"`
	SourceCode        string         `json:"source_code"`
	SourceID          int64          `json:"source_id"`
	IsAbnormal        bool           `json:"is_abnormal"`
	RecommendedAction string         `json:"recommended_action"`
	Evidence          map[string]any `json:"evidence"`
	Status            string         `json:"status"`
	CreatedByID       int64          `json:"created_by_id"`
	ReviewerID        int64          `json:"reviewer_id"`
	CreateTime        time.Time      `json:"create_time"`
	UpdateTime        time.Time      `json:"update_time"`
}
type PRDetail struct {
	Task     PRTask       `json:"task"`
	Rules    []PRRule     `json:"matched_rules"`
	Evidence []PREvidence `json:"evidence_items"`
}
type PRInput struct {
	Title      string `json:"title"`
	SourceType string `json:"source_type"`
	SourceCode string `json:"source_code"`
	SourceID   int64  `json:"source_id"`
}
type PRPayload struct {
	Payload  map[string]any `json:"payload"`
	Scenario string         `json:"scenario"`
}
type PREvaluation struct {
	MatchedRules      []PRRule
	RecommendedAction string
	IsAbnormal        bool
	Status            string
	Evidence          map[string]any
}
type PriceReviewOrder struct {
	ID                int64     `json:"id"`
	Code              string    `json:"code"`
	PurchaseOrderID   int64     `json:"purchase_order_id"`
	InventoryItemID   int64     `json:"inventory_item_id"`
	InventoryItemName string    `json:"inventory_item_name"`
	SupplierID        int64     `json:"supplier_id"`
	SupplierName      string    `json:"supplier_name"`
	QuotedPrice       float64   `json:"quoted_price"`
	Status            string    `json:"status"`
	AISummary         string    `json:"ai_summary"`
	SourceType        string    `json:"source_type"`
	SourceID          int64     `json:"source_id"`
	SourceCode        string    `json:"source_code"`
	CreateTime        time.Time `json:"create_time"`
	UpdateTime        time.Time `json:"update_time"`
}
type PriceDocument struct {
	ID            int64              `json:"id"`
	FileName      string             `json:"file_name"`
	FilePath      string             `json:"file_path"`
	RawText       string             `json:"raw_text"`
	ParsedPayload map[string]float64 `json:"parsed_payload"`
}
type PriceComponent struct {
	ID              int64   `json:"id"`
	ComponentType   string  `json:"component_type"`
	ComponentName   string  `json:"component_name"`
	Amount          float64 `json:"amount"`
	ReferenceAmount float64 `json:"reference_amount"`
	IsAbnormal      bool    `json:"is_abnormal"`
	Remark          string  `json:"remark"`
}
type PriceConclusion struct {
	Result            string   `json:"result"`
	RiskLevel         string   `json:"risk_level"`
	Summary           string   `json:"summary"`
	AbnormalItems     []string `json:"abnormal_items"`
	NegotiationPoints []string `json:"negotiation_points"`
	BenchmarkPrice    float64  `json:"benchmark_price"`
	HistoryAverage    float64  `json:"history_average"`
}
type PriceReviewDetail struct {
	Order      PriceReviewOrder `json:"order"`
	Documents  []PriceDocument  `json:"documents"`
	Components []PriceComponent `json:"components"`
	Conclusion PriceConclusion  `json:"conclusion"`
}
type PriceReviewInput struct {
	PurchaseOrderID int64   `json:"purchase_order_id"`
	InventoryItemID int64   `json:"inventory_item_id"`
	SupplierID      int64   `json:"supplier_id"`
	QuotedPrice     float64 `json:"quoted_price"`
	SourceType      string  `json:"source_type"`
	SourceID        int64   `json:"source_id"`
	SourceCode      string  `json:"source_code"`
}
type PriceDocumentInput struct {
	FileName string `json:"file_name"`
	FilePath string `json:"file_path"`
	RawText  string `json:"raw_text"`
}
type PriceAnalysisInput struct {
	Components       []PriceComponent `json:"components"`
	HistoricalPrices []float64        `json:"historical_prices"`
	MarketPrice      float64          `json:"market_price"`
	TargetPrice      float64          `json:"target_price"`
	ToleranceRate    float64          `json:"tolerance_rate"`
}
type SampleRequest struct {
	ID            int64     `json:"id"`
	Code          string    `json:"code"`
	MaterialName  string    `json:"material_name"`
	Specification string    `json:"specification"`
	SupplierID    int64     `json:"supplier_id"`
	EngineerID    int64     `json:"engineer_id"`
	RequiredDate  time.Time `json:"required_date"`
	Quantity      float64   `json:"quantity"`
	Status        string    `json:"status"`
	Remark        string    `json:"remark"`
	SourceType    string    `json:"source_type"`
	SourceID      int64     `json:"source_id"`
	SourceCode    string    `json:"source_code"`
	CreateTime    time.Time `json:"create_time"`
	UpdateTime    time.Time `json:"update_time"`
}
type SampleReceipt struct {
	ID               int64      `json:"id"`
	ReceivedQuantity float64    `json:"received_quantity"`
	ReceivedAt       time.Time  `json:"received_at"`
	Location         string     `json:"location"`
	PhotoPath        string     `json:"photo_path"`
	ReceiverID       int64      `json:"receiver_id"`
	ReminderCount    int        `json:"reminder_count"`
	PickupRemindedAt *time.Time `json:"pickup_reminded_at"`
}
type SamplePickup struct {
	ID         int64      `json:"id"`
	PickedByID int64      `json:"picked_by_id"`
	PickedAt   *time.Time `json:"picked_at"`
	IsOverdue  bool       `json:"is_overdue"`
	Note       string     `json:"note"`
}
type SampleDetail struct {
	Request  SampleRequest  `json:"request"`
	Receipt  *SampleReceipt `json:"receipt"`
	Pickup   *SamplePickup  `json:"pickup"`
	Reminder string         `json:"reminder"`
}
type SampleInput struct {
	MaterialName  string    `json:"material_name"`
	Specification string    `json:"specification"`
	SupplierID    int64     `json:"supplier_id"`
	EngineerID    int64     `json:"engineer_id"`
	RequiredDate  time.Time `json:"required_date"`
	Quantity      float64   `json:"quantity"`
	Remark        string    `json:"remark"`
	SourceType    string    `json:"source_type"`
	SourceID      int64     `json:"source_id"`
	SourceCode    string    `json:"source_code"`
}
type SampleReceiptInput struct {
	ReceivedQuantity float64    `json:"received_quantity"`
	ReceivedAt       *time.Time `json:"received_at"`
	Location         string     `json:"location"`
	PhotoPath        string     `json:"photo_path"`
}
type SamplePickupInput struct {
	PickedAt *time.Time `json:"picked_at"`
	Note     string     `json:"note"`
}

// SourceSyncResult mirrors the source service counters returned after a sync.
type SourceSyncResult struct {
	ForecastCreated    int      `json:"forecast_created"`
	OutsourceCreated   int      `json:"outsource_created"`
	PRCreated          int      `json:"pr_created"`
	PriceReviewCreated int      `json:"price_review_created"`
	SampleCreated      int      `json:"sample_created"`
	Skipped            []string `json:"skipped"`
}

// SourceSyncStore is implemented by stores that can import live production data.
// It is optional to keep lightweight/in-memory stores useful for API tests.
type SourceSyncStore interface {
	SyncSources(context.Context, int64) (SourceSyncResult, error)
}

type Store interface {
	Dashboard(context.Context) (Dashboard, error)
	ListOutsource(context.Context, ListFilter) ([]OutsourceOrder, error)
	GetOutsource(context.Context, int64) (OutsourceDetail, error)
	CreateOutsource(context.Context, OutsourceInput, int64) (int64, error)
	CheckOutsource(context.Context, int64, []OutsourceItem, int64) (OutsourceDetail, error)
	UpdateOutsourceStatus(context.Context, int64, string, string, int64) (OutsourceOrder, error)
	ListPR(context.Context, ListFilter) ([]PRTask, error)
	GetPR(context.Context, int64) (PRDetail, error)
	CreatePR(context.Context, PRInput, int64) (int64, error)
	EvaluatePR(context.Context, int64, PRPayload, int64) (PRTask, error)
	ApprovePR(context.Context, int64, string, int64) (PRTask, error)
	BatchApprovePR(context.Context, []int64, string, int64) ([]PRTask, error)
	ListPrice(context.Context, ListFilter) ([]PriceReviewOrder, error)
	GetPrice(context.Context, int64) (PriceReviewDetail, error)
	CreatePrice(context.Context, PriceReviewInput, int64) (int64, error)
	AnalyzePrice(context.Context, int64, PriceAnalysisInput, int64) (PriceReviewDetail, error)
	ParsePriceDocument(context.Context, int64, PriceDocumentInput, int64) (PriceReviewDetail, error)
	ListSamples(context.Context, ListFilter) ([]SampleRequest, error)
	GetSample(context.Context, int64) (SampleDetail, error)
	CreateSample(context.Context, SampleInput, int64) (int64, error)
	ReceiveSample(context.Context, int64, SampleReceiptInput, int64) (SampleDetail, error)
	PickupSample(context.Context, int64, SamplePickupInput, int64) (SampleDetail, error)
	RemindSample(context.Context, int64, int64) (SampleDetail, error)
}

func NextOutsourceStatus(current, action string) (string, bool) {
	if alias, ok := map[string]string{"mark_issued": "issue", "notify_pickup": "notify", "close_order": "close"}[action]; ok {
		action = alias
	}
	next, ok := map[string]map[string]string{OutsourceReady: {"start_picking": OutsourcePicking}, OutsourcePicking: {"issue": OutsourceIssued}, OutsourceIssued: {"notify": OutsourceNotified}, OutsourceNotified: {"close": OutsourceClosed}}[current][action]
	return next, ok
}
func NextSampleStatus(current, action string) (string, bool) {
	next, ok := map[string]map[string]string{SampleDraft: {"order": SampleOrdered}, SampleOrdered: {"receive": SamplePickupPending}, SamplePickupPending: {"pickup": SamplePickedUp}, SamplePickedUp: {"close": SampleClosed}}[current][action]
	return next, ok
}
func ValidOutsourceInput(v OutsourceInput) bool {
	return v.Quantity > 0 && v.ProductID >= 0 && v.SupplierID >= 0 && v.ProductionPlanID >= 0 && v.SourceID >= 0
}
func ValidPRInput(v PRInput) bool { return strings.TrimSpace(v.Title) != "" && v.SourceID >= 0 }
func ValidPriceInput(v PriceReviewInput) bool {
	return v.QuotedPrice >= 0 && v.PurchaseOrderID >= 0 && v.InventoryItemID >= 0 && v.SupplierID >= 0 && v.SourceID >= 0
}
func ValidSampleInput(v SampleInput) bool {
	return strings.TrimSpace(v.MaterialName) != "" && !v.RequiredDate.IsZero() && v.Quantity > 0 && v.SourceID >= 0
}
func EvaluatePRPayload(payload map[string]any, rules []PRRule) PREvaluation {
	matched := []PRRule{}
	for _, rule := range rules {
		if rule.Active && matches(payload, rule.Condition) {
			matched = append(matched, rule)
		}
	}
	sort.SliceStable(matched, func(i, j int) bool {
		if matched[i].Priority == matched[j].Priority {
			return matched[i].Code < matched[j].Code
		}
		return matched[i].Priority < matched[j].Priority
	})
	result := PREvaluation{MatchedRules: matched, Evidence: map[string]any{"payload": payload, "matched_rule_codes": []string{}}}
	if len(matched) == 0 {
		result.Status = PRPending
		return result
	}
	result.RecommendedAction = matched[0].RecommendedAction
	codes := make([]string, 0, len(matched))
	for _, rule := range matched {
		codes = append(codes, rule.Code)
	}
	result.Evidence["matched_rule_codes"] = codes
	switch result.RecommendedAction {
	case PRActionManual:
		result.Status = PRManualReview
		result.IsAbnormal = true
	case PRActionApprove, PRActionUrgent:
		result.Status = PRAutoApproved
	case PRActionFilter:
		result.Status = PRRejected
		result.IsAbnormal = true
	default:
		result.Status = PRRuleMatched
	}
	return result
}
func BuildPriceConclusion(quoted float64, components []PriceComponent, historical []float64, market, target, tolerance float64) PriceConclusion {
	if tolerance <= 0 {
		tolerance = .1
	}
	abnormal := []string{}
	points := []string{}
	for _, item := range components {
		if item.ReferenceAmount > 0 && item.Amount > item.ReferenceAmount*(1+tolerance) {
			abnormal = append(abnormal, item.ComponentName)
			points = append(points, item.ComponentName+"成本偏高")
		}
	}
	total := 0.0
	for _, v := range historical {
		if v > 0 {
			total += v
		}
	}
	avg := 0.0
	if len(historical) > 0 {
		avg = total / float64(len(historical))
	}
	refs := []float64{}
	for _, v := range []float64{avg, market, target} {
		if v > 0 {
			refs = append(refs, v)
		}
	}
	benchmark := 0.0
	for _, v := range refs {
		benchmark += v
	}
	if len(refs) > 0 {
		benchmark /= float64(len(refs))
	}
	exceeds := benchmark > 0 && quoted > benchmark*(1+tolerance)
	if exceeds {
		points = append([]string{"报价高于历史/市场/目标基准"}, points...)
	}
	result := PriceApproved
	risk := RiskLow
	summary := "报价处于合理区间"
	if exceeds || len(abnormal) > 0 {
		result = PriceException
		risk = RiskMedium
		summary = "建议议价复核"
		if exceeds && len(abnormal) > 0 {
			risk = RiskHigh
		}
	}
	return PriceConclusion{Result: result, RiskLevel: risk, Summary: summary, AbnormalItems: abnormal, NegotiationPoints: points, BenchmarkPrice: round4(benchmark), HistoryAverage: round4(avg)}
}
func ParsePriceText(raw string) map[string]float64 {
	aliases := map[string][]string{"material_cost": {"原材料成本", "材料成本", "物料成本", "原材料"}, "process_cost": {"工艺成本", "加工成本", "工序成本"}, "labor_cost": {"人工成本", "人工"}, "loss_cost": {"损耗成本", "损耗"}, "package_cost": {"包装成本", "包装"}, "logistics_cost": {"物流成本", "运费", "物流"}, "profit_cost": {"利润成本", "利润"}}
	result := map[string]float64{}
	for field, names := range aliases {
		for _, name := range names {
			marker := strings.Index(raw, name)
			if marker < 0 {
				continue
			}
			tail := strings.TrimLeft(raw[marker+len(name):], " ：:\t")
			value := 0.0
			_, err := fmt.Sscanf(tail, "%f", &value)
			if err == nil {
				result[field] = round4(value)
				break
			}
		}
	}
	return result
}
func matches(payload, condition map[string]any) bool {
	for key, expected := range condition {
		if payload[key] != expected {
			return false
		}
	}
	return true
}
func round4(v float64) float64 { return math.Round(v*10000) / 10000 }
