package financecore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"strconv"
	"strings"
	"time"
)

const bankAliasConfigKey = "finance_bank_import_field_aliases"

type normalizedBankRow struct {
	TransactionNo, TransactionDate, Direction, Amount, Counterparty, Purpose string
	InvoiceCode                                                              string
}

func (s MySQLStore) BankImportAliases(ctx context.Context) (map[string][]string, error) {
	var raw string
	err := s.db.QueryRowContext(ctx, "SELECT value FROM system_configuration WHERE `key`=? AND is_active=1", bankAliasConfigKey).Scan(&raw)
	if errors.Is(err, sql.ErrNoRows) {
		return defaultBankImportAliases(), nil
	}
	if err != nil {
		return nil, err
	}
	var aliases map[string][]string
	if err := json.Unmarshal([]byte(raw), &aliases); err != nil {
		return defaultBankImportAliases(), nil
	}
	return cleanBankAliases(aliases)
}

func (s MySQLStore) SaveBankImportAliases(ctx context.Context, aliases map[string][]string) (map[string][]string, error) {
	aliases, err := cleanBankAliases(aliases)
	if err != nil {
		return nil, err
	}
	payload, err := json.Marshal(aliases)
	if err != nil {
		return nil, err
	}
	_, err = s.db.ExecContext(ctx, "INSERT INTO system_configuration (`key`,value,description,is_active,created_at,updated_at) VALUES (?,?,'银行流水导入字段别名',1,NOW(),NOW()) ON DUPLICATE KEY UPDATE value=VALUES(value),description=VALUES(description),is_active=1,updated_at=NOW()", bankAliasConfigKey, string(payload))
	return aliases, err
}

func (s MySQLStore) ImportBankTransactions(ctx context.Context, input BankImportInput) (BankImportResult, error) {
	aliases, err := s.BankImportAliases(ctx)
	if err != nil {
		return BankImportResult{}, err
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return BankImportResult{}, err
	}
	defer tx.Rollback()
	var balance float64
	if err = tx.QueryRowContext(ctx, "SELECT current_balance FROM finance_account WHERE id=? AND status='active' FOR UPDATE", input.AccountID).Scan(&balance); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return BankImportResult{}, errors.New("未找到可用的资金账户")
		}
		return BankImportResult{}, err
	}
	result := BankImportResult{Items: make([]BankImportItem, 0, len(input.Rows))}
	for _, source := range input.Rows {
		row, normalizeErr := normalizeBankRow(source, aliases)
		if normalizeErr != nil {
			return BankImportResult{}, normalizeErr
		}
		existing, found, queryErr := findBankDuplicate(ctx, tx, input.AccountID, row)
		if queryErr != nil {
			return BankImportResult{}, queryErr
		}
		if found {
			result.SkippedCount++
			result.Items = append(result.Items, BankImportItem{TransactionNo: row.TransactionNo, Status: "skipped", BankTransactionID: existing})
			continue
		}
		relatedType, relatedID := "", int64(0)
		if row.InvoiceCode != "" {
			err = tx.QueryRowContext(ctx, "SELECT id FROM finance_invoice WHERE code=?", row.InvoiceCode).Scan(&relatedID)
			if err == nil {
				relatedType = "invoice"
			} else if !errors.Is(err, sql.ErrNoRows) {
				return BankImportResult{}, err
			}
		}
		status := "unmatched"
		if relatedType != "" {
			status = "matched"
		}
		execResult, execErr := tx.ExecContext(ctx, "INSERT INTO finance_bank_transaction(account_id,transaction_date,direction,amount,counterparty,transaction_no,purpose,match_status,related_type,related_id,create_time,remark) VALUES(?,?,?,?,?,?,?,?,?,?,UNIX_TIMESTAMP(),'导入创建')", input.AccountID, row.TransactionDate, row.Direction, row.Amount, row.Counterparty, row.TransactionNo, row.Purpose, status, relatedType, relatedID)
		if execErr != nil {
			return BankImportResult{}, execErr
		}
		id, execErr := execResult.LastInsertId()
		if execErr != nil {
			return BankImportResult{}, execErr
		}
		amount, _ := strconv.ParseFloat(row.Amount, 64)
		if row.Direction == "in" {
			balance += amount
		} else {
			balance -= amount
		}
		result.CreatedCount++
		result.Items = append(result.Items, BankImportItem{TransactionNo: row.TransactionNo, Status: "created", BankTransactionID: id})
	}
	if _, err = tx.ExecContext(ctx, "UPDATE finance_account SET current_balance=? WHERE id=?", moneyString(balance), input.AccountID); err != nil {
		return BankImportResult{}, err
	}
	if err = tx.Commit(); err != nil {
		return BankImportResult{}, err
	}
	return result, nil
}

func (s MySQLStore) ImportBankReconciliation(ctx context.Context, input ReconciliationImportInput) (BankReconciliationResult, error) {
	aliases, err := s.BankImportAliases(ctx)
	if err != nil {
		return BankReconciliationResult{}, err
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return BankReconciliationResult{}, err
	}
	defer tx.Rollback()
	var bookBalance float64
	if err = tx.QueryRowContext(ctx, "SELECT current_balance FROM finance_account WHERE id=? AND status='active' FOR UPDATE", input.AccountID).Scan(&bookBalance); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return BankReconciliationResult{}, errors.New("未找到可用的资金账户")
		}
		return BankReconciliationResult{}, err
	}
	items := make([]map[string]any, 0, len(input.Rows))
	summary := ReconciliationSummary{}
	for _, source := range input.Rows {
		row, normalizeErr := normalizeBankRow(source, aliases)
		if normalizeErr != nil {
			return BankReconciliationResult{}, normalizeErr
		}
		id, found, queryErr := findBankDuplicate(ctx, tx, input.AccountID, row)
		if queryErr != nil {
			return BankReconciliationResult{}, queryErr
		}
		status := "mismatch"
		systemRecords := []map[string]any{}
		if found {
			status = "matched"
			summary.MatchedCount++
		} else {
			summary.MismatchCount++
			systemRecords, queryErr = reconciliationCandidates(ctx, tx, input.AccountID, row)
			if queryErr != nil {
				return BankReconciliationResult{}, queryErr
			}
		}
		items = append(items, map[string]any{"transaction_no": row.TransactionNo, "status": status, "imported": map[string]any{"transaction_date": row.TransactionDate, "direction": row.Direction, "amount": row.Amount, "counterparty": row.Counterparty, "invoice_code": row.InvoiceCode}, "bank_transaction_id": id, "system_records": systemRecords})
	}
	summary.TotalCount = len(items)
	bankBalance := bookBalance
	if strings.TrimSpace(input.BankBalance) != "" {
		bankBalance, err = strconv.ParseFloat(input.BankBalance, 64)
		if err != nil {
			return BankReconciliationResult{}, errors.New("银行余额格式不正确")
		}
	}
	difference := bankBalance - bookBalance
	status := "balanced"
	if math.Abs(difference) > 0.000001 || summary.MismatchCount > 0 {
		status = "difference"
	}
	detail, err := json.Marshal(map[string]any{"summary": summary, "items": items})
	if err != nil {
		return BankReconciliationResult{}, err
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO finance_bank_reconciliation(account_id,period,book_balance,bank_balance,difference_amount,status,reconciled_by,reconciled_time,create_time,remark) VALUES(?,?,?,?,?,?,?,UNIX_TIMESTAMP(),UNIX_TIMESTAMP(),?) ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id),book_balance=VALUES(book_balance),bank_balance=VALUES(bank_balance),difference_amount=VALUES(difference_amount),status=VALUES(status),reconciled_by=VALUES(reconciled_by),reconciled_time=VALUES(reconciled_time),remark=VALUES(remark)", input.AccountID, input.Period, moneyString(bookBalance), moneyString(bankBalance), moneyString(difference), status, input.OperatorID, string(detail))
	if err != nil {
		return BankReconciliationResult{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return BankReconciliationResult{}, err
	}
	if id == 0 {
		if err = tx.QueryRowContext(ctx, "SELECT id FROM finance_bank_reconciliation WHERE account_id=? AND period=?", input.AccountID, input.Period).Scan(&id); err != nil {
			return BankReconciliationResult{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return BankReconciliationResult{}, err
	}
	return BankReconciliationResult{ReconciliationID: id, Summary: summary}, nil
}

func (s MySQLStore) GetBankReconciliation(ctx context.Context, id int64) (map[string]any, error) {
	var raw string
	if err := s.db.QueryRowContext(ctx, "SELECT remark FROM finance_bank_reconciliation WHERE id=?", id).Scan(&raw); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrBankReconciliationNotFound
		}
		return nil, err
	}
	data := map[string]any{"summary": map[string]any{}, "items": []any{}}
	if strings.TrimSpace(raw) == "" {
		return data, nil
	}
	if err := json.Unmarshal([]byte(raw), &data); err != nil {
		return data, nil
	}
	return data, nil
}

func (s MySQLStore) FinanceDashboard(ctx context.Context) (map[string]any, error) {
	var expenseCount, approvedExpenses, pendingExpenses, invoiceCount, incomeCount, paymentCount, bankCount, unmatchedBanks, differences int
	var expenseAmount, invoiceAmount, enteredAmount, incomeAmount, paymentAmount, bankAmount float64
	monthExpense := "expense_time>=UNIX_TIMESTAMP(DATE_FORMAT(CURDATE(),'%Y-%m-01'))"
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(cost),0),COALESCE(SUM(check_status=2),0),COALESCE(SUM(check_status=0),0) FROM finance_expense WHERE "+monthExpense).Scan(&expenseCount, &expenseAmount, &approvedExpenses, &pendingExpenses); err != nil {
		return nil, err
	}
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(amount),0),COALESCE(SUM(enter_amount),0) FROM finance_invoice WHERE create_time>=UNIX_TIMESTAMP(DATE_FORMAT(CURDATE(),'%Y-%m-01'))").Scan(&invoiceCount, &invoiceAmount, &enteredAmount); err != nil {
		return nil, err
	}
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(amount),0) FROM finance_income WHERE income_date>=DATE_FORMAT(CURDATE(),'%Y-%m-01')").Scan(&incomeCount, &incomeAmount); err != nil {
		return nil, err
	}
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(amount),0) FROM finance_payment WHERE payment_date>=DATE_FORMAT(CURDATE(),'%Y-%m-01')").Scan(&paymentCount, &paymentAmount); err != nil {
		return nil, err
	}
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(amount),0),COALESCE(SUM(match_status='unmatched'),0) FROM finance_bank_transaction WHERE transaction_date>=DATE_FORMAT(CURDATE(),'%Y-%m-01')").Scan(&bankCount, &bankAmount, &unmatchedBanks); err != nil {
		return nil, err
	}
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM finance_bank_reconciliation WHERE status='difference'").Scan(&differences); err != nil {
		return nil, err
	}
	return map[string]any{"period": map[string]any{"type": "monthly", "start": time.Now().Format("2006-01-02"), "end": time.Now().Format("2006-01-02")}, "expense_stats": map[string]any{"total_count": expenseCount, "total_amount": expenseAmount, "approved_count": approvedExpenses, "pending_count": pendingExpenses}, "invoice_stats": map[string]any{"total_count": invoiceCount, "total_amount": invoiceAmount, "enter_amount": enteredAmount, "uncollected_amount": math.Max(0, invoiceAmount-enteredAmount)}, "income_stats": map[string]any{"total_count": incomeCount, "total_amount": incomeAmount}, "payment_stats": map[string]any{"total_count": paymentCount, "total_amount": paymentAmount}, "bank_stats": map[string]any{"total_count": bankCount, "total_amount": bankAmount, "unmatched_count": unmatchedBanks, "difference_count": differences}}, nil
}

func findBankDuplicate(ctx context.Context, tx *sql.Tx, accountID int64, row normalizedBankRow) (int64, bool, error) {
	var id int64
	if row.TransactionNo != "" {
		err := tx.QueryRowContext(ctx, "SELECT id FROM finance_bank_transaction WHERE account_id=? AND transaction_no=? ORDER BY id LIMIT 1", accountID, row.TransactionNo).Scan(&id)
		if err == nil {
			return id, true, nil
		}
		if !errors.Is(err, sql.ErrNoRows) {
			return 0, false, err
		}
	}
	query := "SELECT id FROM finance_bank_transaction WHERE account_id=? AND transaction_date=? AND direction=? AND amount=?"
	args := []any{accountID, row.TransactionDate, row.Direction, row.Amount}
	if row.Counterparty != "" {
		query += " AND counterparty=?"
		args = append(args, row.Counterparty)
	} else if row.Purpose != "" {
		query += " AND purpose=?"
		args = append(args, row.Purpose)
	}
	err := tx.QueryRowContext(ctx, query+" ORDER BY id LIMIT 1", args...).Scan(&id)
	if err == nil {
		return id, true, nil
	}
	if errors.Is(err, sql.ErrNoRows) {
		return 0, false, nil
	}
	return 0, false, err
}

func reconciliationCandidates(ctx context.Context, tx *sql.Tx, accountID int64, row normalizedBankRow) ([]map[string]any, error) {
	items := []map[string]any{}
	if row.InvoiceCode != "" {
		var id int64
		var code string
		var amount float64
		err := tx.QueryRowContext(ctx, "SELECT id,code,amount FROM finance_invoice WHERE code=?", row.InvoiceCode).Scan(&id, &code, &amount)
		if err == nil {
			items = append(items, map[string]any{"record_type": "invoice", "id": id, "code": code, "amount": amount})
		} else if !errors.Is(err, sql.ErrNoRows) {
			return nil, err
		}
	}
	if len(items) == 0 {
		rows, err := tx.QueryContext(ctx, "SELECT id,transaction_no,amount FROM finance_bank_transaction WHERE account_id=? ORDER BY transaction_date DESC,id DESC LIMIT 5", accountID)
		if err != nil {
			return nil, err
		}
		defer rows.Close()
		for rows.Next() {
			var id int64
			var no string
			var amount float64
			if err = rows.Scan(&id, &no, &amount); err != nil {
				return nil, err
			}
			items = append(items, map[string]any{"record_type": "bank_transaction", "id": id, "amount": amount, "transaction_no": no})
		}
		if err = rows.Err(); err != nil {
			return nil, err
		}
	}
	return items, nil
}

func normalizeBankRow(source map[string]any, aliases map[string][]string) (normalizedBankRow, error) {
	value := func(key string) string {
		for _, alias := range aliases[key] {
			if candidate, ok := source[alias]; ok && strings.TrimSpace(fmt.Sprint(candidate)) != "" {
				return strings.TrimSpace(fmt.Sprint(candidate))
			}
		}
		return ""
	}
	amountRaw := strings.ReplaceAll(value("amount"), ",", "")
	amount, err := strconv.ParseFloat(amountRaw, 64)
	if err != nil || amount == 0 {
		return normalizedBankRow{}, errors.New("交易金额格式不正确")
	}
	direction := strings.ToLower(value("direction"))
	if direction == "收入" || direction == "贷" || direction == "贷方" || direction == "in" {
		direction = "in"
	} else if direction == "支出" || direction == "借" || direction == "借方" || direction == "out" {
		direction = "out"
	} else if amount < 0 {
		direction = "out"
	} else {
		direction = "in"
	}
	amount = math.Abs(amount)
	date, err := bankDate(value("transaction_date"))
	if err != nil {
		return normalizedBankRow{}, errors.New("交易时间格式不正确")
	}
	return normalizedBankRow{TransactionNo: value("transaction_no"), TransactionDate: date, Direction: direction, Amount: moneyString(amount), Counterparty: value("counterparty"), Purpose: value("purpose"), InvoiceCode: value("invoice_code")}, nil
}

func bankDate(raw string) (string, error) {
	raw = strings.TrimSpace(raw)
	for _, layout := range []string{"2006-01-02 15:04:05", "2006-01-02", time.RFC3339} {
		if value, err := time.ParseInLocation(layout, raw, time.Local); err == nil {
			return value.Format("2006-01-02 15:04:05"), nil
		}
	}
	return "", errors.New("invalid bank date")
}
func moneyString(value float64) string { return fmt.Sprintf("%.2f", value) }

var _ BankStore = MySQLStore{}
var _ FinanceStatisticsStore = MySQLStore{}
