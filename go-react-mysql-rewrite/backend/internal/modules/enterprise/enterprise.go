package enterprise

import (
	"context"
	"errors"
	"net/http"
)

var ErrNotFound = errors.New("enterprise not found")

type Enterprise struct {
	ID         int64  `json:"id"`
	Title      string `json:"title"`
	City       string `json:"city"`
	Bank       string `json:"bank"`
	BankNumber string `json:"bank_sn"`
	TaxNumber  string `json:"tax_num"`
	Phone      string `json:"phone"`
	Address    string `json:"address"`
	Remark     string `json:"remark"`
	Status     int    `json:"status"`
	CreatedAt  int64  `json:"create_time"`
	UpdatedAt  int64  `json:"update_time"`
}

type EnterpriseInput struct {
	Title      string
	City       string
	Bank       string
	BankNumber string
	TaxNumber  string
	Phone      string
	Address    string
	Remark     string
	Status     int
}

type Store interface {
	List(context.Context) ([]Enterprise, error)
	Get(context.Context, int64) (Enterprise, error)
	Create(context.Context, EnterpriseInput) (Enterprise, error)
	Update(context.Context, int64, EnterpriseInput) error
}

type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
