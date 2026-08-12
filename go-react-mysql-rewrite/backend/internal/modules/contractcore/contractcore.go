package contractcore

import (
	"context"
	"net/http"
	"time"
)

type Supplier struct {
	ID                                                                                                                           int64 `json:"id"`
	Name, Code, ContactPerson, ContactPhone, ContactEmail, Address, TaxNumber, BankAccount, BankName, CreditLevel, BusinessScope string
	Active                                                                                                                       bool   `json:"is_active"`
	CreatedAt                                                                                                                    string `json:"created_at"`
}
type Input struct {
	Name, Code, ContactPerson, ContactPhone, ContactEmail, Address, TaxNumber, BankAccount, BankName, CreditLevel, BusinessScope string
	Active                                                                                                                       bool
}
type Store interface {
	List(context.Context, string) ([]Supplier, int, error)
	Create(context.Context, Input) (Supplier, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
type Contract struct {
	ID          int64  `json:"id"`
	Code        string `json:"code"`
	Name        string `json:"name"`
	CustomerID  int64  `json:"customer_id"`
	Customer    string `json:"customer"`
	CategoryID  int64  `json:"category_id"`
	Types       int64  `json:"types"`
	Cost        string `json:"cost"`
	SignTime    string `json:"sign_time"`
	StartTime   string `json:"start_time"`
	EndTime     string `json:"end_time"`
	TaxIncluded bool   `json:"is_tax"`
	Tax         string `json:"tax"`
	Content     string `json:"content"`
	Remark      string `json:"remark"`
	CheckStatus int64  `json:"check_status"`
	ArchiveTime int64  `json:"archive_time"`
	StopTime    int64  `json:"stop_time"`
	VoidTime    int64  `json:"void_time"`
	CreateTime  string `json:"create_time"`
}
type ContractInput struct {
	Code, Name, Customer, Cost, Content, Remark string
	CustomerID, CategoryID, Types               int64
	SignTime, StartTime, EndTime                int64
	TaxIncluded                                 bool
	Tax                                         string
}
type ContractFilter struct {
	Search    string
	Status    int64
	Lifecycle string
	Page      int
	Limit     int
}
type ContractStore interface {
	ListContracts(context.Context, ContractFilter) ([]Contract, int, error)
	CreateContract(context.Context, ContractInput) (Contract, error)
	UpdateContract(context.Context, int64, ContractInput) error
	DeleteContract(context.Context, []int64) error
}
type ContractDetailStore interface {
	GetContract(context.Context, int64) (Contract, error)
}
type ContractPatch struct{ Fields map[string]any }
type ContractPatchStore interface {
	PatchContract(context.Context, int64, ContractPatch) error
}
type ContractAction struct {
	ID, ActorID int64
	Kind        string
	Remark      string
}
type ContractLifecycleStore interface {
	TransitionContract(context.Context, ContractAction) error
}
type ContractAIReview struct {
	ID             int64            `json:"id"`
	ContractID     int64            `json:"contract_id"`
	ReviewVersion  int              `json:"review_version"`
	ReviewType     string           `json:"review_type"`
	RiskLevel      string           `json:"overall_risk_level"`
	Summary        string           `json:"overall_summary"`
	ContractInfo   map[string]any   `json:"contract_info"`
	ClauseReviews  []map[string]any `json:"clause_reviews"`
	Conclusion     []map[string]any `json:"review_conclusion"`
	Recommendation string           `json:"final_recommendation"`
	CrossCheck     []map[string]any `json:"data_cross_check"`
	CreatedAt      string           `json:"reviewed_at"`
}
type ContractAIReviewStore interface {
	CreateAIReview(context.Context, ContractAIReview) (ContractAIReview, error)
	ListAIReviews(context.Context, int64) ([]ContractAIReview, error)
	GetAIReview(context.Context, int64) (ContractAIReview, error)
}
type Purchase struct {
	ID, CategoryID, ProjectID, Types, CheckStatus, ApprovalID int64
	Name, Code, Category, ProjectName, Amount                 string
	SignTime, StartTime, EndTime, CreateTime                  string
	Remark                                                    string `json:"remark"`
}
type PurchaseInput struct {
	Name, Code, Amount, Remark, ShareIDs, CheckUIDs, CheckHistoryUIDs, FileIDs string
	CategoryID, ProjectID, Types, CheckStatus, AdminID                         int64
	PreparedUID, SignUID, KeeperUID                                            int64
	SignTime, StartTime, EndTime                                               time.Time
}
type PurchasePatch struct{ Fields map[string]any }
type PurchasePatchStore interface {
	PatchPurchase(context.Context, int64, PurchasePatch) error
}
type PurchaseFilter struct {
	Search string
	Status int64
	Page   int
	Limit  int
}
type PurchaseStore interface {
	ListPurchases(context.Context, PurchaseFilter) ([]Purchase, int, error)
	GetPurchase(context.Context, int64) (Purchase, error)
	CreatePurchase(context.Context, PurchaseInput) (Purchase, error)
	UpdatePurchase(context.Context, int64, PurchaseInput) error
	DeletePurchase(context.Context, []int64) error
	TransitionPurchase(context.Context, ContractAction) error
}
type Handler struct {
	store         Store
	contracts     ContractStore
	details       ContractDetailStore
	contractPatch ContractPatchStore
	lifecycle     ContractLifecycleStore
	reviews       ContractAIReviewStore
	purchases     PurchaseStore
	purchasePatch PurchasePatchStore
	currentUser   func(*http.Request) (int64, bool)
}

type Option func(*Handler)

func WithCurrentUser(currentUser func(*http.Request) (int64, bool)) Option {
	return func(handler *Handler) { handler.currentUser = currentUser }
}

func NewHandler(s Store, options ...Option) Handler {
	h := Handler{store: s}
	if contracts, ok := s.(ContractStore); ok {
		h.contracts = contracts
	}
	if details, ok := s.(ContractDetailStore); ok {
		h.details = details
	}
	if patcher, ok := s.(ContractPatchStore); ok {
		h.contractPatch = patcher
	}
	if lifecycle, ok := s.(ContractLifecycleStore); ok {
		h.lifecycle = lifecycle
	}
	if reviews, ok := s.(ContractAIReviewStore); ok {
		h.reviews = reviews
	}
	if purchases, ok := s.(PurchaseStore); ok {
		h.purchases = purchases
	}
	if patcher, ok := s.(PurchasePatchStore); ok {
		h.purchasePatch = patcher
	}
	for _, option := range options {
		option(&h)
	}
	return h
}

var _ http.Handler
