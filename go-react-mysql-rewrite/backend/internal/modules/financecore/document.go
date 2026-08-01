package financecore

import "context"

// Invoice, Income and Payment mirror the legacy finance documents. Monetary
// values intentionally remain decimal strings so the HTTP API never loses cents.
type Invoice struct {
	ID           int64  `json:"id"`
	Code         string `json:"code"`
	Amount       string `json:"amount"`
	EnterAmount  string `json:"enter_amount"`
	InvoiceTitle string `json:"invoice_title"`
	InvoiceTax   string `json:"invoice_tax"`
	Remark       string `json:"remark"`
	CreateTime   string `json:"create_time"`
	CustomerID   int64  `json:"customer_id"`
	ContractID   int64  `json:"contract_id"`
	ProjectID    int64  `json:"project_id"`
	OpenStatus   int64  `json:"open_status"`
	InvoiceType  int64  `json:"invoice_type"`
	EnterStatus  int64  `json:"enter_status"`
	OpenTime     int64  `json:"open_time"`
	EnterTime    int64  `json:"enter_time"`
}

type InvoiceInput struct {
	Code, Amount, InvoiceTitle, InvoiceTax, Remark string
	CustomerID, ContractID, ProjectID, InvoiceType int64
}

type Income struct {
	ID         int64  `json:"id"`
	InvoiceID  int64  `json:"invoice_id"`
	Amount     string `json:"amount"`
	IncomeDate string `json:"income_date"`
	Remark     string `json:"remark"`
	CreateTime string `json:"create_time"`
}

type IncomeInput struct {
	InvoiceID                  int64
	Amount, IncomeDate, Remark string
}

type Payment struct {
	ID                 int64  `json:"id"`
	ExpenseID          int64  `json:"expense_id"`
	CustomerID         int64  `json:"customer_id"`
	OrderID            int64  `json:"order_id"`
	PurchaseOrderID    int64  `json:"purchase_order_id"`
	PurchaseContractID int64  `json:"purchase_contract_id"`
	ProjectID          int64  `json:"project_id"`
	Amount             string `json:"amount"`
	PaymentDate        string `json:"payment_date"`
	Remark             string `json:"remark"`
	CreateTime         string `json:"create_time"`
}

type PaymentInput struct {
	ExpenseID, CustomerID, OrderID, PurchaseOrderID, PurchaseContractID, ProjectID int64
	Amount, PaymentDate, Remark                                                    string
}

type DocumentStore interface {
	ListInvoices(context.Context, string) ([]Invoice, int, error)
	CreateInvoice(context.Context, InvoiceInput) (Invoice, error)
	UpdateInvoice(context.Context, int64, InvoiceInput) error
	DeleteInvoice(context.Context, int64) error
	ListIncomes(context.Context, string) ([]Income, int, error)
	CreateIncome(context.Context, IncomeInput) (Income, error)
	DeleteIncome(context.Context, int64) error
	ListPayments(context.Context, string) ([]Payment, int, error)
	CreatePayment(context.Context, PaymentInput) (Payment, error)
	DeletePayment(context.Context, int64) error
}
