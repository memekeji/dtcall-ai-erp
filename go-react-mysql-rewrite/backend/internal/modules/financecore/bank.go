package financecore

import (
	"context"
	"errors"
	"strings"
)

var ErrBankReconciliationNotFound = errors.New("bank reconciliation not found")

// BankImportInput deliberately carries source rows as objects. This supports
// JSON integrations as well as uploaded CSV rows after header mapping.
type BankImportInput struct {
	AccountID         int64
	Rows              []map[string]any
	AutoCreateRelated bool
	OperatorID        int64
}

type ReconciliationImportInput struct {
	AccountID   int64
	Period      string
	BankBalance string
	Rows        []map[string]any
	OperatorID  int64
}

type BankImportItem struct {
	TransactionNo     string `json:"transaction_no"`
	Status            string `json:"status"`
	BankTransactionID int64  `json:"bank_transaction_id"`
}

type BankImportResult struct {
	CreatedCount int              `json:"created_count"`
	SkippedCount int              `json:"skipped_count"`
	Items        []BankImportItem `json:"items"`
}

type ReconciliationSummary struct {
	MatchedCount  int `json:"matched_count"`
	MismatchCount int `json:"mismatch_count"`
	TotalCount    int `json:"total_count"`
}

type BankReconciliationResult struct {
	ReconciliationID int64                 `json:"reconciliation_id"`
	Summary          ReconciliationSummary `json:"summary"`
}

type BankStore interface {
	ImportBankTransactions(context.Context, BankImportInput) (BankImportResult, error)
	ImportBankReconciliation(context.Context, ReconciliationImportInput) (BankReconciliationResult, error)
	GetBankReconciliation(context.Context, int64) (map[string]any, error)
	BankImportAliases(context.Context) (map[string][]string, error)
	SaveBankImportAliases(context.Context, map[string][]string) (map[string][]string, error)
}

type FinanceStatisticsStore interface {
	FinanceDashboard(context.Context) (map[string]any, error)
}

func defaultBankImportAliases() map[string][]string {
	return map[string][]string{
		"transaction_no":   {"transaction_no", "流水号", "交易流水号"},
		"transaction_date": {"transaction_date", "交易时间", "交易日期"},
		"direction":        {"direction", "收支方向", "借贷方向"},
		"amount":           {"amount", "交易金额", "金额"},
		"counterparty":     {"counterparty", "交易对方", "对方户名", "客户名称", "供应商名称"},
		"purpose":          {"purpose", "用途", "摘要", "备注"},
		"customer_name":    {"customer_name", "客户", "客户名称"},
		"supplier_name":    {"supplier_name", "供应商", "供应商名称"},
		"order_number":     {"order_number", "订单编号", "客户订单"},
		"contract_number":  {"contract_number", "合同编号", "合同号"},
		"invoice_code":     {"invoice_code", "发票号", "发票编号"},
	}
}

func cleanBankAliases(raw map[string][]string) (map[string][]string, error) {
	defaults := defaultBankImportAliases()
	if len(raw) == 0 {
		return defaults, nil
	}
	for key, values := range raw {
		if _, ok := defaults[key]; !ok {
			return nil, errors.New("unsupported bank import field")
		}
		clean := make([]string, 0, len(values))
		seen := map[string]bool{}
		for _, value := range values {
			value = strings.TrimSpace(value)
			if value != "" && !seen[value] {
				clean = append(clean, value)
				seen[value] = true
			}
		}
		if len(clean) > 0 {
			defaults[key] = clean
		}
	}
	return defaults, nil
}
