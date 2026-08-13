package crmleads

import (
	"context"
	"errors"
	"net/http"
)

const (
	StatusNew       = "new"
	StatusAssigned  = "assigned"
	StatusContacted = "contacted"
	StatusNurturing = "nurturing"
	StatusQualified = "qualified"
	StatusInvalid   = "invalid"
	StatusConverted = "converted"
)

var ErrNotFound = errors.New("线索不存在或无权访问")

type Lead struct {
	ID              int64  `json:"id"`
	CompanyName     string `json:"company_name"`
	ContactName     string `json:"contact_name"`
	Position        string `json:"position"`
	Phone           string `json:"phone"`
	Email           string `json:"email"`
	Source          string `json:"source"`
	SourceDetail    string `json:"source_detail"`
	Industry        string `json:"industry"`
	CompanySize     string `json:"company_size"`
	ProductInterest string `json:"product_interest"`
	Status          string `json:"status"`
	StatusLabel     string `json:"status_label"`
	Score           int    `json:"score"`
	OwnerID         int64  `json:"owner_id"`
	OwnerName       string `json:"owner_name"`
	DepartmentID    int64  `json:"department_id"`
	DepartmentName  string `json:"department_name"`
	NextFollowAt    string `json:"next_follow_at"`
	LastActivityAt  string `json:"last_activity_at"`
	CreatedAt       string `json:"created_at"`
	InvalidReason   string `json:"invalid_reason,omitempty"`
}

type Input struct {
	CompanyName, ContactName, Position, Phone, Email, Source, SourceDetail, Industry, CompanySize, ProductInterest string
	Score                                                                                                          int
	NextFollowAt                                                                                                   string
}

type Filter struct {
	Search, Status        string
	OwnerID, DepartmentID int64
	Page, Limit           int
}
type ActionResult struct {
	ID      int64  `json:"id"`
	OK      bool   `json:"ok"`
	Message string `json:"message"`
}
type Conversion struct {
	LeadID        int64  `json:"lead_id"`
	CustomerID    int64  `json:"customer_id"`
	ContactID     int64  `json:"contact_id"`
	OpportunityID *int64 `json:"opportunity_id"`
}

type Store interface {
	List(context.Context, int64, Filter) ([]Lead, int, error)
	Get(context.Context, int64, int64) (Lead, error)
	Create(context.Context, int64, Input) (Lead, error)
	Update(context.Context, int64, int64, Input) (Lead, error)
	Duplicates(context.Context, int64, int64) ([]Lead, error)
	Assign(context.Context, int64, []int64, int64, int64) ([]ActionResult, error)
	Invalidate(context.Context, int64, []int64, string) ([]ActionResult, error)
	Convert(context.Context, int64, int64) (Conversion, error)
}
type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	currentUser CurrentUser
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}

func statusLabel(status string) string {
	return map[string]string{StatusNew: "新建", StatusAssigned: "已分配", StatusContacted: "已联系", StatusNurturing: "培育中", StatusQualified: "已确认", StatusInvalid: "无效", StatusConverted: "已转化"}[status]
}
