package financecore

import (
	"context"
	"net/http"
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
type User func(*http.Request) (int64, bool)
type Handler struct {
	s         Store
	u         User
	documents DocumentStore
}

func WithUser(u User) func(*Handler) { return func(h *Handler) { h.u = u } }
func NewHandler(s Store, o ...func(*Handler)) Handler {
	h := Handler{s: s}
	if documents, ok := s.(DocumentStore); ok {
		h.documents = documents
	}
	for _, x := range o {
		x(&h)
	}
	return h
}
