package customerprofile

import (
	"context"
	"net/http"
)

type Customer struct {
	ID           int64  `json:"id"`
	Name         string `json:"name"`
	SourceID     int64  `json:"source_id"`
	SourceName   string `json:"source_name"`
	GradeName    string `json:"grade_name"`
	IntentName   string `json:"intent_name"`
	GradeID      int64  `json:"grade_id"`
	IndustryID   int64  `json:"industry_id"`
	ServicesID   int64  `json:"services_id"`
	Province     string `json:"province"`
	City         string `json:"city"`
	District     string `json:"district"`
	Town         string `json:"town"`
	Address      string `json:"address"`
	Content      string `json:"content"`
	Market       string `json:"market"`
	Remark       string `json:"remark"`
	TaxBank      string `json:"tax_bank"`
	TaxBankSN    string `json:"tax_banksn"`
	TaxNum       string `json:"tax_num"`
	TaxMobile    string `json:"tax_mobile"`
	TaxAddress   string `json:"tax_address"`
	CreatedAt    string `json:"created_at"`
	ContactName  string `json:"contact_name,omitempty"`
	ContactPhone string `json:"contact_phone,omitempty"`
	DiscardTime  string `json:"discard_time,omitempty"`
	Grade        string `json:"grade,omitempty"`
	Source       string `json:"source,omitempty"`
}

type Input struct {
	Name                                      string
	SourceID, GradeID, IndustryID, ServicesID int64
	Province, City, District, Town, Address   string
	Content, Market, Remark                   string
	TaxBank, TaxBankSN, TaxNum                string
	TaxMobile, TaxAddress                     string
}

type Filter struct {
	Search      string
	SourceID    int64
	Page, Limit int
}

type ImportProgress struct {
	TaskID  string `json:"task_id"`
	Status  string `json:"status"`
	Percent int    `json:"percent"`
	Message string `json:"message"`
	Total   int    `json:"total"`
	Success int    `json:"success"`
	Error   int    `json:"error"`
	Errors  string `json:"errors,omitempty"`
}

type Store interface {
	List(context.Context, int64, Filter) ([]Customer, int, error)
	Create(context.Context, int64, Input) (Customer, error)
	Update(context.Context, int64, int64, Input) error
	MoveToPublic(context.Context, int64, int64) error
	ListPublic(context.Context, Filter) ([]Customer, int, error)
	ListAbandoned(context.Context, Filter) ([]Customer, int, error)
	SharedEmployees(context.Context, int64, int64) ([]int64, error)
	SetSharedEmployees(context.Context, int64, int64, []int64) error
	ClaimPublic(context.Context, int64, int64) error
	Discard(context.Context, int64, int64) error
	Restore(context.Context, int64, int64) error
	CleanAbandoned(context.Context, int) (int, error)
	AutoMoveToPublic(context.Context, int) (int, error)
	ImportProgress(context.Context, string) (ImportProgress, error)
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
