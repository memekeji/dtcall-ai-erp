package invoicerequest

import (
	"context"
	"database/sql"
	"fmt"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, userID int64, tab string) ([]Request, int, error) {
	where, args := " WHERE 1=1", []any{}
	switch tab {
	case "1":
		where += " AND r.applicant_id=?"
		args = append(args, userID)
	case "2":
		where += " AND r.status='pending'"
	case "3":
		where += " AND r.reviewer_id=? AND r.status<>'pending'"
		args = append(args, userID)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM finance_invoice_request r"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, `SELECT r.id,r.order_id,COALESCE(o.order_number,''),COALESCE(c.name,''),CAST(r.amount AS CHAR),r.invoice_type,r.invoice_title,r.tax_number,r.reason,r.remark,r.status,r.applicant_id,COALESCE(app.name,''),r.reviewer_id,COALESCE(reviewer.name,''),r.review_comment,r.invoice_id,DATE_FORMAT(FROM_UNIXTIME(r.create_time),'%Y-%m-%d %H:%i:%s'),CASE WHEN r.review_time>0 THEN DATE_FORMAT(FROM_UNIXTIME(r.review_time),'%Y-%m-%d %H:%i:%s') ELSE '' END FROM finance_invoice_request r LEFT JOIN mimu_customer_order o ON o.id=r.order_id LEFT JOIN mimu_customer c ON c.id=o.customer_id LEFT JOIN mimu_admin app ON app.id=r.applicant_id LEFT JOIN mimu_admin reviewer ON reviewer.id=r.reviewer_id`+where+" ORDER BY r.create_time DESC,r.id DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Request{}
	for rows.Next() {
		item := Request{}
		if err := rows.Scan(&item.ID, &item.OrderID, &item.OrderNumber, &item.CustomerName, &item.Amount, &item.InvoiceType, &item.InvoiceTitle, &item.TaxNumber, &item.Reason, &item.Remark, &item.Status, &item.ApplicantID, &item.Applicant, &item.ReviewerID, &item.Reviewer, &item.ReviewComment, &item.InvoiceID, &item.CreateTime, &item.ReviewTime); err != nil {
			return nil, 0, err
		}
		decorate(&item)
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Request, error) {
	items, _, err := s.listByID(ctx, id)
	if err != nil {
		return Request{}, err
	}
	if len(items) == 0 {
		return Request{}, ErrNotFound
	}
	return items[0], nil
}
func (s MySQLStore) listByID(ctx context.Context, id int64) ([]Request, int, error) {
	// Reuse the display query while retaining consistent names for old detail consumers.
	where, args := " WHERE r.id=?", []any{id}
	rows, err := s.db.QueryContext(ctx, `SELECT r.id,r.order_id,COALESCE(o.order_number,''),COALESCE(c.name,''),CAST(r.amount AS CHAR),r.invoice_type,r.invoice_title,r.tax_number,r.reason,r.remark,r.status,r.applicant_id,COALESCE(app.name,''),r.reviewer_id,COALESCE(reviewer.name,''),r.review_comment,r.invoice_id,DATE_FORMAT(FROM_UNIXTIME(r.create_time),'%Y-%m-%d %H:%i:%s'),CASE WHEN r.review_time>0 THEN DATE_FORMAT(FROM_UNIXTIME(r.review_time),'%Y-%m-%d %H:%i:%s') ELSE '' END FROM finance_invoice_request r LEFT JOIN mimu_customer_order o ON o.id=r.order_id LEFT JOIN mimu_customer c ON c.id=o.customer_id LEFT JOIN mimu_admin app ON app.id=r.applicant_id LEFT JOIN mimu_admin reviewer ON reviewer.id=r.reviewer_id`+where, args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Request{}
	for rows.Next() {
		item := Request{}
		if err := rows.Scan(&item.ID, &item.OrderID, &item.OrderNumber, &item.CustomerName, &item.Amount, &item.InvoiceType, &item.InvoiceTitle, &item.TaxNumber, &item.Reason, &item.Remark, &item.Status, &item.ApplicantID, &item.Applicant, &item.ReviewerID, &item.Reviewer, &item.ReviewComment, &item.InvoiceID, &item.CreateTime, &item.ReviewTime); err != nil {
			return nil, 0, err
		}
		decorate(&item)
		items = append(items, item)
	}
	return items, len(items), rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Request, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Request{}, err
	}
	defer tx.Rollback()
	var exists int
	if err := tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer_order WHERE id=? AND delete_time=0", input.OrderID).Scan(&exists); err != nil {
		return Request{}, err
	}
	if exists == 0 {
		return Request{}, ErrNotFound
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO finance_invoice_request(order_id,applicant_id,amount,invoice_type,invoice_title,tax_number,reason,remark,create_time) VALUES(?,?,?,?,?,?,?,?,UNIX_TIMESTAMP())", input.OrderID, userID, input.Amount, input.InvoiceType, input.InvoiceTitle, input.TaxNumber, input.Reason, input.Remark)
	if err != nil {
		return Request{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Request{}, err
	}
	if _, err := tx.ExecContext(ctx, "UPDATE mimu_customer_order SET invoice_request_status='requested',invoice_request_user_id=?,invoice_request_time=NOW() WHERE id=?", userID, input.OrderID); err != nil {
		return Request{}, err
	}
	if err := tx.Commit(); err != nil {
		return Request{}, err
	}
	return Request{ID: id, OrderID: input.OrderID, Amount: input.Amount, InvoiceType: int(input.InvoiceType), InvoiceTitle: input.InvoiceTitle, TaxNumber: input.TaxNumber, Reason: input.Reason, Remark: input.Remark, Status: "pending", ApplicantID: userID, CreateTime: time.Now().Format("2006-01-02 15:04:05")}, nil
}
func (s MySQLStore) Approve(ctx context.Context, userID, requestID int64, action, comment string) (Request, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Request{}, err
	}
	defer tx.Rollback()
	var item Request
	var customerID, contractID int64
	err = tx.QueryRowContext(ctx, "SELECT r.id,r.order_id,CAST(r.amount AS CHAR),r.invoice_type,r.invoice_title,r.tax_number,r.reason,r.status,r.applicant_id,COALESCE(o.customer_id,0),COALESCE(o.contract_id,0) FROM finance_invoice_request r LEFT JOIN mimu_customer_order o ON o.id=r.order_id WHERE r.id=? FOR UPDATE", requestID).Scan(&item.ID, &item.OrderID, &item.Amount, &item.InvoiceType, &item.InvoiceTitle, &item.TaxNumber, &item.Reason, &item.Status, &item.ApplicantID, &customerID, &contractID)
	if err == sql.ErrNoRows {
		return Request{}, ErrNotFound
	}
	if err != nil {
		return Request{}, err
	}
	if item.Status != "pending" {
		return Request{}, ErrAlreadyHandled
	}
	if _, err := tx.ExecContext(ctx, "UPDATE finance_invoice_request SET status=?,reviewer_id=?,review_time=UNIX_TIMESTAMP(),review_comment=? WHERE id=?", action, userID, comment, requestID); err != nil {
		return Request{}, err
	}
	item.ReviewerID, item.ReviewComment = userID, comment
	if action == "approved" {
		code := fmt.Sprintf("FP%s%06d", time.Now().Format("20060102150405"), requestID)
		result, err := tx.ExecContext(ctx, "INSERT INTO finance_invoice(code,customer_id,contract_id,amount,admin_id,invoice_type,invoice_title,invoice_tax,remark,create_time) VALUES(?,?,?,?,?,?,?,?,?,UNIX_TIMESTAMP())", code, customerID, contractID, item.Amount, item.ApplicantID, item.InvoiceType, item.InvoiceTitle, item.TaxNumber, item.Reason)
		if err != nil {
			return Request{}, err
		}
		invoiceID, err := result.LastInsertId()
		if err != nil {
			return Request{}, err
		}
		if _, err := tx.ExecContext(ctx, "UPDATE finance_invoice_request SET status='invoiced',invoice_id=?,invoice_time=UNIX_TIMESTAMP() WHERE id=?", invoiceID, requestID); err != nil {
			return Request{}, err
		}
		if _, err := tx.ExecContext(ctx, "UPDATE mimu_customer_order SET invoice_request_status='approved' WHERE id=?", item.OrderID); err != nil {
			return Request{}, err
		}
		item.Status, item.InvoiceID = "invoiced", invoiceID
	} else if _, err := tx.ExecContext(ctx, "UPDATE mimu_customer_order SET invoice_request_status='rejected' WHERE id=?", item.OrderID); err != nil {
		return Request{}, err
	}
	if err := tx.Commit(); err != nil {
		return Request{}, err
	}
	decorate(&item)
	return item, nil
}
func decorate(item *Request) {
	item.InvoiceTypeDisplay = map[int]string{1: "增值税专用发票", 2: "普通发票", 3: "电子发票"}[item.InvoiceType]
	item.StatusDisplay = map[string]string{"pending": "待审核", "approved": "已批准", "rejected": "已拒绝", "invoiced": "已开票"}[strings.TrimSpace(item.Status)]
}
