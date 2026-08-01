package financecore

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"math"
)

func (s MySQLStore) ListInvoices(ctx context.Context, keywords string) ([]Invoice, int, error) {
	where, args := " WHERE 1=1", []any{}
	if keywords != "" {
		where += " AND (code LIKE ? OR invoice_title LIKE ?)"
		term := "%" + keywords + "%"
		args = append(args, term, term)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM finance_invoice"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,code,CAST(amount AS CHAR),CAST(enter_amount AS CHAR),invoice_title,invoice_tax,customer_id,contract_id,project_id,open_status,invoice_type,enter_status,open_time,enter_time,remark,DATE_FORMAT(FROM_UNIXTIME(create_time),'%Y-%m-%d %H:%i:%s') FROM finance_invoice"+where+" ORDER BY create_time DESC,id DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Invoice{}
	for rows.Next() {
		var item Invoice
		if err := rows.Scan(&item.ID, &item.Code, &item.Amount, &item.EnterAmount, &item.InvoiceTitle, &item.InvoiceTax, &item.CustomerID, &item.ContractID, &item.ProjectID, &item.OpenStatus, &item.InvoiceType, &item.EnterStatus, &item.OpenTime, &item.EnterTime, &item.Remark, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) CreateInvoice(ctx context.Context, input InvoiceInput) (Invoice, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO finance_invoice(code,customer_id,contract_id,project_id,amount,invoice_type,invoice_title,invoice_tax,remark,create_time) VALUES(?,?,?,?,?,?,?,?,?,UNIX_TIMESTAMP())", input.Code, input.CustomerID, input.ContractID, input.ProjectID, input.Amount, input.InvoiceType, input.InvoiceTitle, input.InvoiceTax, input.Remark)
	if err != nil {
		return Invoice{}, err
	}
	id, err := result.LastInsertId()
	return Invoice{ID: id, Code: input.Code, Amount: input.Amount, InvoiceTitle: input.InvoiceTitle, InvoiceTax: input.InvoiceTax}, err
}

func (s MySQLStore) UpdateInvoice(ctx context.Context, id int64, input InvoiceInput) error {
	result, err := s.db.ExecContext(ctx, "UPDATE finance_invoice SET code=?,customer_id=?,contract_id=?,project_id=?,amount=?,invoice_type=?,invoice_title=?,invoice_tax=?,remark=? WHERE id=?", input.Code, input.CustomerID, input.ContractID, input.ProjectID, input.Amount, input.InvoiceType, input.InvoiceTitle, input.InvoiceTax, input.Remark, id)
	return financeAffected(result, err)
}
func (s MySQLStore) DeleteInvoice(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM finance_invoice WHERE id=?", id)
	return financeAffected(result, err)
}

func (s MySQLStore) ListIncomes(ctx context.Context, keywords string) ([]Income, int, error) {
	where, args := " WHERE 1=1", []any{}
	if keywords != "" {
		where += " AND (i.remark LIKE ? OR invoice.code LIKE ?)"
		term := "%" + keywords + "%"
		args = append(args, term, term)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM finance_income i LEFT JOIN finance_invoice invoice ON invoice.id=i.invoice_id"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT i.id,i.invoice_id,CAST(i.amount AS CHAR),DATE_FORMAT(i.income_date,'%Y-%m-%d %H:%i:%s'),i.remark,DATE_FORMAT(FROM_UNIXTIME(i.create_time),'%Y-%m-%d %H:%i:%s') FROM finance_income i LEFT JOIN finance_invoice invoice ON invoice.id=i.invoice_id"+where+" ORDER BY i.income_date DESC,i.id DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Income{}
	for rows.Next() {
		var item Income
		if err := rows.Scan(&item.ID, &item.InvoiceID, &item.Amount, &item.IncomeDate, &item.Remark, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) CreateIncome(ctx context.Context, input IncomeInput) (Income, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Income{}, err
	}
	defer tx.Rollback()
	var total, entered float64
	if err = tx.QueryRowContext(ctx, "SELECT amount,enter_amount FROM finance_invoice WHERE id=? FOR UPDATE", input.InvoiceID).Scan(&total, &entered); err != nil {
		return Income{}, err
	}
	amount, _ := money(input.Amount)
	if amount > total-entered+0.000001 {
		return Income{}, errors.New("income exceeds invoice balance")
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO finance_income(invoice_id,amount,income_date,remark,create_time) VALUES(?,?,?, ?,UNIX_TIMESTAMP())", input.InvoiceID, input.Amount, input.IncomeDate, input.Remark)
	if err != nil {
		return Income{}, err
	}
	newEntered := entered + amount
	status := 1
	if newEntered+0.000001 >= total {
		status = 2
	}
	if _, err = tx.ExecContext(ctx, "UPDATE finance_invoice SET enter_amount=?,enter_status=?,enter_time=UNIX_TIMESTAMP() WHERE id=?", fmt.Sprintf("%.2f", newEntered), status, input.InvoiceID); err != nil {
		return Income{}, err
	}
	if err = tx.Commit(); err != nil {
		return Income{}, err
	}
	id, err := result.LastInsertId()
	return Income{ID: id, InvoiceID: input.InvoiceID, Amount: input.Amount, IncomeDate: input.IncomeDate, Remark: input.Remark}, err
}

func (s MySQLStore) DeleteIncome(ctx context.Context, id int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var invoiceID int64
	var amount float64
	if err = tx.QueryRowContext(ctx, "SELECT invoice_id,amount FROM finance_income WHERE id=? FOR UPDATE", id).Scan(&invoiceID, &amount); err != nil {
		return err
	}
	var total, entered float64
	if err = tx.QueryRowContext(ctx, "SELECT amount,enter_amount FROM finance_invoice WHERE id=? FOR UPDATE", invoiceID).Scan(&total, &entered); err != nil {
		return err
	}
	result, err := tx.ExecContext(ctx, "DELETE FROM finance_income WHERE id=?", id)
	if err != nil {
		return err
	}
	if err = financeAffected(result, nil); err != nil {
		return err
	}
	newEntered := math.Max(0, entered-amount)
	status := 0
	if newEntered > 0 {
		status = 1
	}
	if newEntered+0.000001 >= total {
		status = 2
	}
	if _, err = tx.ExecContext(ctx, "UPDATE finance_invoice SET enter_amount=?,enter_status=?,enter_time=UNIX_TIMESTAMP() WHERE id=?", fmt.Sprintf("%.2f", newEntered), status, invoiceID); err != nil {
		return err
	}
	return tx.Commit()
}

func (s MySQLStore) ListPayments(ctx context.Context, keywords string) ([]Payment, int, error) {
	where, args := " WHERE 1=1", []any{}
	if keywords != "" {
		where += " AND remark LIKE ?"
		args = append(args, "%"+keywords+"%")
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM finance_payment"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,expense_id,customer_id,order_id,purchase_order_id,purchase_contract_id,project_id,CAST(amount AS CHAR),DATE_FORMAT(payment_date,'%Y-%m-%d %H:%i:%s'),remark,DATE_FORMAT(FROM_UNIXTIME(create_time),'%Y-%m-%d %H:%i:%s') FROM finance_payment"+where+" ORDER BY payment_date DESC,id DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Payment{}
	for rows.Next() {
		var item Payment
		if err := rows.Scan(&item.ID, &item.ExpenseID, &item.CustomerID, &item.OrderID, &item.PurchaseOrderID, &item.PurchaseContractID, &item.ProjectID, &item.Amount, &item.PaymentDate, &item.Remark, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) CreatePayment(ctx context.Context, input PaymentInput) (Payment, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO finance_payment(expense_id,customer_id,order_id,purchase_order_id,purchase_contract_id,project_id,amount,payment_date,remark,create_time) VALUES(?,?,?,?,?,?,?,?,?,UNIX_TIMESTAMP())", input.ExpenseID, input.CustomerID, input.OrderID, input.PurchaseOrderID, input.PurchaseContractID, input.ProjectID, input.Amount, input.PaymentDate, input.Remark)
	if err != nil {
		return Payment{}, err
	}
	id, err := result.LastInsertId()
	return Payment{ID: id, Amount: input.Amount, PaymentDate: input.PaymentDate, Remark: input.Remark}, err
}
func (s MySQLStore) DeletePayment(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM finance_payment WHERE id=?", id)
	return financeAffected(result, err)
}

func money(raw string) (float64, error) {
	var value float64
	_, err := fmt.Sscan(raw, &value)
	return value, err
}
func financeAffected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected == 0 {
		return errors.New("finance document not found")
	}
	return nil
}

var _ DocumentStore = MySQLStore{}
