package crmcommercial

import (
	"errors"
	"fmt"
	"math/big"
	"time"
)

const (
	TaskPending    = "pending"
	TaskInProgress = "in_progress"
	TaskCompleted  = "completed"
	TaskCancelled  = "cancelled"
)

var activityTypes = map[string]bool{"phone": true, "email": true, "meeting": true, "visit": true, "chat": true, "note": true}
var taskPriorities = map[string]bool{"low": true, "normal": true, "high": true, "urgent": true}

type SalesActivity struct {
	ID              int64     `json:"id"`
	ActivityType    string    `json:"activity_type"`
	Subject         string    `json:"subject"`
	Content         string    `json:"content"`
	OccurredAt      time.Time `json:"occurred_at"`
	DurationMinutes int       `json:"duration_minutes"`
	CustomerID      int64     `json:"customer_id"`
	OpportunityID   int64     `json:"opportunity_id"`
}
type ActivityInput struct {
	OpportunityID   int64  `json:"opportunity_id"`
	ActivityType    string `json:"activity_type"`
	Subject         string `json:"subject"`
	Content         string `json:"content"`
	OccurredAt      string `json:"occurred_at"`
	DurationMinutes int    `json:"duration_minutes"`
}
type SalesTask struct {
	ID            int64      `json:"id"`
	Title         string     `json:"title"`
	Description   string     `json:"description"`
	Status        string     `json:"status"`
	Priority      string     `json:"priority"`
	DueAt         *time.Time `json:"due_at,omitempty"`
	CompletedAt   *time.Time `json:"completed_at,omitempty"`
	Result        string     `json:"result"`
	CustomerID    int64      `json:"customer_id"`
	OpportunityID int64      `json:"opportunity_id"`
}
type TaskInput struct {
	OpportunityID int64  `json:"opportunity_id"`
	Title         string `json:"title"`
	Description   string `json:"description"`
	Priority      string `json:"priority"`
	DueAt         string `json:"due_at"`
}
type TaskFilter struct {
	Status  string
	Overdue bool
}
type ActivityTaskCenter struct {
	Tasks         []SalesTask     `json:"tasks"`
	Activities    []SalesActivity `json:"activities"`
	Opportunities []Opportunity   `json:"opportunities"`
	TaskStatuses  []string        `json:"task_statuses"`
	ActivityTypes []string        `json:"activity_types"`
}

func ValidateActivityInput(in ActivityInput) error {
	if in.OpportunityID < 1 {
		return errors.New("商机必填")
	}
	if !activityTypes[in.ActivityType] {
		return errors.New("活动类型无效")
	}
	if in.Subject == "" {
		return errors.New("活动主题不能为空")
	}
	if in.DurationMinutes < 0 {
		return errors.New("活动时长不能小于零")
	}
	return nil
}
func ValidateTaskInput(in TaskInput) error {
	if in.OpportunityID < 1 {
		return errors.New("商机必填")
	}
	if in.Title == "" {
		return errors.New("任务标题不能为空")
	}
	if in.Priority == "" {
		in.Priority = "normal"
	}
	if !taskPriorities[in.Priority] {
		return errors.New("任务优先级无效")
	}
	return nil
}
func parseOptionalTime(value string) (*time.Time, error) {
	if value == "" {
		return nil, nil
	}
	for _, layout := range []string{time.RFC3339, "2006-01-02T15:04:05", "2006-01-02 15:04:05"} {
		if parsed, err := time.Parse(layout, value); err == nil {
			return &parsed, nil
		}
	}
	return nil, errors.New("时间格式不正确")
}
func taskStatuses() []string {
	return []string{TaskPending, TaskInProgress, TaskCompleted, TaskCancelled}
}
func activityTypeList() []string {
	return []string{"phone", "email", "meeting", "visit", "chat", "note"}
}

const (
	QuoteDraft     = "draft"
	QuoteSubmitted = "submitted"
	QuoteApproved  = "approved"
	QuoteRejected  = "rejected"
	QuoteAccepted  = "accepted"
	QuoteConverted = "converted"
)

type Opportunity struct {
	ID                int64  `json:"id"`
	Name              string `json:"name"`
	CustomerID        int64  `json:"customer_id"`
	PipelineID        int64  `json:"pipeline_id"`
	Stage             string `json:"stage"`
	Amount            string `json:"amount"`
	Version           int64  `json:"version"`
	ExpectedCloseDate string `json:"expected_close_date"`
}
type OpportunityInput struct {
	Name              string `json:"name"`
	CustomerID        int64  `json:"customer_id"`
	PipelineID        int64  `json:"pipeline_id"`
	Stage             string `json:"stage"`
	Amount            string `json:"amount"`
	ExpectedCloseDate string `json:"expected_close_date"`
}
type Quote struct {
	ID                                    int64  `json:"id"`
	Number                                string `json:"number"`
	OpportunityID                         int64  `json:"opportunity_id"`
	CustomerID                            int64  `json:"customer_id"`
	Status                                string `json:"status"`
	TotalAmount                           string `json:"total_amount"`
	Version                               int64  `json:"version"`
	RejectReason                          string `json:"reject_reason"`
	ConvertedOrderID, ConvertedContractID int64  `json:"converted_order_id"`
}
type QuoteInput struct {
	OpportunityID int64  `json:"opportunity_id"`
	CustomerID    int64  `json:"customer_id"`
	Title         string `json:"title"`
	ValidUntil    string `json:"valid_until"`
}
type QuoteLine struct {
	ID            int64  `json:"id"`
	QuoteID       int64  `json:"quote_id"`
	ProductName   string `json:"product_name"`
	Specification string `json:"specification"`
	Quantity      string `json:"quantity"`
	UnitPrice     string `json:"unit_price"`
	DiscountRate  string `json:"discount_rate"`
	Amount        string `json:"amount"`
}
type QuoteLineInput struct {
	ProductName   string `json:"product_name"`
	Specification string `json:"specification"`
	Quantity      string `json:"quantity"`
	UnitPrice     string `json:"unit_price"`
	DiscountRate  string `json:"discount_rate"`
}
type Conversion struct {
	OrderID, ContractID         int64
	OrderNumber, ContractNumber string
}

func TransitionOpportunity(item *Opportunity, target string, version int64) error {
	if item.Version != version {
		return errors.New("商机版本已变更，请刷新后重试")
	}
	if item.Stage == "won" || item.Stage == "lost" {
		return errors.New("已关闭商机不能再变更阶段")
	}
	if target == "" || target == item.Stage {
		return errors.New("商机阶段未变更或无效")
	}
	item.Stage, item.Version = target, item.Version+1
	return nil
}
func TransitionQuote(item *Quote, target string, version int64) error {
	if item.Version != version {
		return errors.New("报价版本已变更，请刷新后重试")
	}
	allowed := map[string]map[string]bool{QuoteDraft: {QuoteSubmitted: true}, QuoteSubmitted: {QuoteApproved: true, QuoteRejected: true}, QuoteApproved: {QuoteAccepted: true}, QuoteRejected: {QuoteDraft: true}, QuoteAccepted: {QuoteConverted: true}}
	if !allowed[item.Status][target] {
		return errors.New("报价状态不允许该操作")
	}
	if (target == QuoteSubmitted || target == QuoteApproved || target == QuoteAccepted) && !positive(item.TotalAmount) {
		return errors.New("报价金额必须大于零")
	}
	item.Status, item.Version = target, item.Version+1
	return nil
}
func ConvertQuote(item *Quote, version int64) (Conversion, error) {
	if item.Status == QuoteConverted {
		return Conversion{item.ConvertedOrderID, item.ConvertedContractID, fmt.Sprintf("SO-%d", item.ConvertedOrderID), fmt.Sprintf("CT-%d", item.ConvertedContractID)}, nil
	}
	if err := TransitionQuote(item, QuoteConverted, version); err != nil {
		return Conversion{}, err
	}
	seed := time.Now().UnixNano() % 100000000
	item.ConvertedOrderID, item.ConvertedContractID = seed, seed+1
	return Conversion{seed, seed + 1, fmt.Sprintf("SO-%d", seed), fmt.Sprintf("CT-%d", seed+1)}, nil
}
func NewQuoteLine(input QuoteLineInput) (QuoteLine, error) {
	if input.ProductName == "" || !positive(input.Quantity) || !positive(input.UnitPrice) {
		return QuoteLine{}, errors.New("产品、数量和单价必须有效")
	}
	if input.DiscountRate == "" {
		input.DiscountRate = "1"
	}
	if !betweenZeroAndOne(input.DiscountRate) {
		return QuoteLine{}, errors.New("折扣必须在零到一之间")
	}
	q, _ := new(big.Rat).SetString(input.Quantity)
	p, _ := new(big.Rat).SetString(input.UnitPrice)
	d, _ := new(big.Rat).SetString(input.DiscountRate)
	return QuoteLine{ProductName: input.ProductName, Specification: input.Specification, Quantity: input.Quantity, UnitPrice: input.UnitPrice, DiscountRate: input.DiscountRate, Amount: new(big.Rat).Mul(new(big.Rat).Mul(q, p), d).FloatString(2)}, nil
}
func positive(value string) bool { n, ok := new(big.Rat).SetString(value); return ok && n.Sign() > 0 }
func betweenZeroAndOne(value string) bool {
	n, ok := new(big.Rat).SetString(value)
	return ok && n.Sign() >= 0 && n.Cmp(big.NewRat(1, 1)) <= 0
}
