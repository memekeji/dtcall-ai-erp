package financecore

import (
	"context"
	"errors"
	"net/http"
)

var (
	ErrExpenseNotFound             = errors.New("expense not found")
	ErrExpenseInvalidStatus        = errors.New("expense status does not allow submission")
	ErrExpenseApprovalNotFound     = errors.New("expense approval not found")
	ErrExpenseApprovalForbidden    = errors.New("expense approval task forbidden")
	ErrExpenseApprovalFlowNotFound = errors.New("expense approval flow not found")
)

type Expense struct {
	ID                       int64 `json:"id"`
	Code, Cost, Remark       string
	IncomeMonth, ExpenseTime int64
	CheckStatus              int `json:"check_status"`
}
type Input struct {
	Cost, Remark             string
	IncomeMonth, ExpenseTime int64
}
type Store interface {
	List(context.Context, int64, string) ([]Expense, int, error)
	Create(context.Context, int64, Input) (Expense, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
type ExpenseApprovalStore interface {
	SubmitExpenseApproval(context.Context, int64, int64) (int64, error)
	ProcessExpenseApproval(context.Context, int64, int64, string, string) error
}
type User func(*http.Request) (int64, bool)
type Handler struct {
	s               Store
	u               User
	documents       DocumentStore
	approvals       ExpenseApprovalStore
	bank            BankStore
	statisticsStore FinanceStatisticsStore
}

func WithUser(u User) func(*Handler) { return func(h *Handler) { h.u = u } }
func NewHandler(s Store, o ...func(*Handler)) Handler {
	h := Handler{s: s}
	if documents, ok := s.(DocumentStore); ok {
		h.documents = documents
	}
	if approvals, ok := s.(ExpenseApprovalStore); ok {
		h.approvals = approvals
	}
	if bank, ok := s.(BankStore); ok {
		h.bank = bank
	}
	if statistics, ok := s.(FinanceStatisticsStore); ok {
		h.statisticsStore = statistics
	}
	for _, x := range o {
		x(&h)
	}
	return h
}
