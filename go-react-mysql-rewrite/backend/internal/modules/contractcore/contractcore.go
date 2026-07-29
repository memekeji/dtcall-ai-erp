package contractcore

import (
	"context"
	"net/http"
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
type Handler struct{ store Store }

func NewHandler(s Store) Handler { return Handler{s} }

var _ http.Handler
