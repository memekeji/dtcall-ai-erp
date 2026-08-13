package invoicerequest

import (
	"context"
	"errors"
	"net/http"
)

var (
	ErrNotFound       = errors.New("invoice request not found")
	ErrAlreadyHandled = errors.New("invoice request already handled")
)

type Request struct {
	ID                 int64  `json:"id"`
	OrderID            int64  `json:"order_id"`
	OrderNumber        string `json:"order_number"`
	CustomerName       string `json:"customer_name"`
	Amount             string `json:"amount"`
	InvoiceType        int    `json:"invoice_type"`
	InvoiceTypeDisplay string `json:"invoice_type_display"`
	InvoiceTitle       string `json:"invoice_title"`
	TaxNumber          string `json:"tax_number"`
	Reason             string `json:"reason"`
	Remark             string `json:"remark"`
	Status             string `json:"status"`
	StatusDisplay      string `json:"status_display"`
	ApplicantID        int64  `json:"applicant_id"`
	Applicant          string `json:"applicant"`
	ReviewerID         int64  `json:"reviewer_id"`
	Reviewer           string `json:"reviewer"`
	ReviewComment      string `json:"review_comment"`
	InvoiceID          int64  `json:"invoice_id"`
	CreateTime         string `json:"create_time"`
	ReviewTime         string `json:"review_time"`
}

type Input struct {
	OrderID, InvoiceType int64
	Amount, InvoiceTitle, TaxNumber, Reason, Remark string
}

type Store interface {
	List(context.Context, int64, string) ([]Request, int, error)
	Get(context.Context, int64) (Request, error)
	Create(context.Context, int64, Input) (Request, error)
	Approve(context.Context, int64, int64, string, string) (Request, error)
}

type User func(*http.Request) (int64, bool)
type Handler struct { store Store; user User }

func NewHandler(store Store, opts ...func(*Handler)) Handler {
	h := Handler{store: store}
	for _, opt := range opts { opt(&h) }
	return h
}
func WithUser(user User) func(*Handler) { return func(h *Handler) { h.user = user } }
