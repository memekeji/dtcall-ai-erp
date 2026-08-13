package crmcommercial

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) ListOpportunities(ctx context.Context) ([]Opportunity, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,name,customer_id,pipeline_id,stage_code,amount,COALESCE(DATE_FORMAT(expected_close_date,'%Y-%m-%d'),''),version FROM crm_opportunity ORDER BY id DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Opportunity{}
	for rows.Next() {
		var x Opportunity
		if e = rows.Scan(&x.ID, &x.Name, &x.CustomerID, &x.PipelineID, &x.Stage, &x.Amount, &x.ExpectedCloseDate, &x.Version); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) GetOpportunity(ctx context.Context, id int64) (Opportunity, error) {
	var x Opportunity
	e := s.db.QueryRowContext(ctx, "SELECT id,name,customer_id,pipeline_id,stage_code,amount,COALESCE(DATE_FORMAT(expected_close_date,'%Y-%m-%d'),''),version FROM crm_opportunity WHERE id=?", id).Scan(&x.ID, &x.Name, &x.CustomerID, &x.PipelineID, &x.Stage, &x.Amount, &x.ExpectedCloseDate, &x.Version)
	return x, e
}
func (s MySQLStore) CreateOpportunity(ctx context.Context, in OpportunityInput) (Opportunity, error) {
	if in.Stage == "" {
		in.Stage = "qualification"
	}
	if in.Amount == "" {
		in.Amount = "0"
	}
	res, e := s.db.ExecContext(ctx, "INSERT INTO crm_opportunity(name,customer_id,pipeline_id,stage_code,amount,expected_close_date) VALUES(?,?,?,?,?,NULLIF(?,''))", in.Name, in.CustomerID, in.PipelineID, in.Stage, in.Amount, in.ExpectedCloseDate)
	if e != nil {
		return Opportunity{}, e
	}
	id, e := res.LastInsertId()
	if e != nil {
		return Opportunity{}, e
	}
	return s.GetOpportunity(ctx, id)
}
func (s MySQLStore) MoveOpportunity(ctx context.Context, id int64, stage string, version int64) (Opportunity, error) {
	res, e := s.db.ExecContext(ctx, "UPDATE crm_opportunity SET stage_code=?,version=version+1,update_time=NOW(6) WHERE id=? AND version=? AND stage_code NOT IN ('won','lost')", stage, id, version)
	if e != nil {
		return Opportunity{}, e
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return Opportunity{}, errors.New("商机版本冲突或已关闭")
	}
	return s.GetOpportunity(ctx, id)
}
func (s MySQLStore) ListQuotes(ctx context.Context) ([]Quote, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,number,opportunity_id,customer_id,status,total_amount,version,reject_reason,converted_order_id,converted_contract_id FROM crm_quote ORDER BY id DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Quote{}
	for rows.Next() {
		var x Quote
		if e = rows.Scan(&x.ID, &x.Number, &x.OpportunityID, &x.CustomerID, &x.Status, &x.TotalAmount, &x.Version, &x.RejectReason, &x.ConvertedOrderID, &x.ConvertedContractID); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) GetQuote(ctx context.Context, id int64) (Quote, []QuoteLine, error) {
	var q Quote
	e := s.db.QueryRowContext(ctx, "SELECT id,number,opportunity_id,customer_id,status,total_amount,version,reject_reason,converted_order_id,converted_contract_id FROM crm_quote WHERE id=?", id).Scan(&q.ID, &q.Number, &q.OpportunityID, &q.CustomerID, &q.Status, &q.TotalAmount, &q.Version, &q.RejectReason, &q.ConvertedOrderID, &q.ConvertedContractID)
	if e != nil {
		return q, nil, e
	}
	rows, e := s.db.QueryContext(ctx, "SELECT id,quote_id,product_name,specification,quantity,unit_price,discount_rate,amount FROM crm_quote_line WHERE quote_id=? ORDER BY id", id)
	if e != nil {
		return q, nil, e
	}
	defer rows.Close()
	lines := []QuoteLine{}
	for rows.Next() {
		var l QuoteLine
		if e = rows.Scan(&l.ID, &l.QuoteID, &l.ProductName, &l.Specification, &l.Quantity, &l.UnitPrice, &l.DiscountRate, &l.Amount); e != nil {
			return q, nil, e
		}
		lines = append(lines, l)
	}
	return q, lines, rows.Err()
}
func (s MySQLStore) CreateQuote(ctx context.Context, in QuoteInput) (Quote, error) {
	num := fmt.Sprintf("Q-%s", time.Now().Format("20060102150405.000"))
	res, e := s.db.ExecContext(ctx, "INSERT INTO crm_quote(number,title,opportunity_id,customer_id) VALUES(?,?,?,?)", num, in.Title, in.OpportunityID, in.CustomerID)
	if e != nil {
		return Quote{}, e
	}
	id, e := res.LastInsertId()
	if e != nil {
		return Quote{}, e
	}
	quote, _, e := s.GetQuote(ctx, id)
	return quote, e
}
func (s MySQLStore) SaveQuoteLine(ctx context.Context, qid int64, in QuoteLineInput) (QuoteLine, error) {
	line, e := NewQuoteLine(in)
	if e != nil {
		return line, e
	}
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return line, e
	}
	defer tx.Rollback()
	var status string
	if e = tx.QueryRowContext(ctx, "SELECT status FROM crm_quote WHERE id=? FOR UPDATE", qid).Scan(&status); e != nil {
		return line, e
	}
	if status != QuoteDraft {
		return line, errors.New("仅草稿报价可维护明细")
	}
	res, e := tx.ExecContext(ctx, "INSERT INTO crm_quote_line(quote_id,product_name,specification,quantity,unit_price,discount_rate,amount) VALUES(?,?,?,?,?,?,?)", qid, line.ProductName, line.Specification, line.Quantity, line.UnitPrice, line.DiscountRate, line.Amount)
	if e != nil {
		return line, e
	}
	if _, e = tx.ExecContext(ctx, "UPDATE crm_quote SET total_amount=(SELECT COALESCE(SUM(amount),0) FROM crm_quote_line WHERE quote_id=?),update_time=NOW(6) WHERE id=?", qid, qid); e != nil {
		return line, e
	}
	if e = tx.Commit(); e != nil {
		return line, e
	}
	line.ID, _ = res.LastInsertId()
	line.QuoteID = qid
	return line, nil
}
func (s MySQLStore) QuoteAction(ctx context.Context, id int64, action string, version int64, reason string) (Quote, Conversion, error) {
	target := map[string]string{"submit": QuoteSubmitted, "approve": QuoteApproved, "reject": QuoteRejected, "revise": QuoteDraft, "accept": QuoteAccepted}[action]
	if action == "convert" {
		target = QuoteConverted
	}
	if target == "" {
		return Quote{}, Conversion{}, errors.New("不支持的报价操作")
	}
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return Quote{}, Conversion{}, e
	}
	defer tx.Rollback()
	var status, total string
	var customerID, orderID, contractID int64
	e = tx.QueryRowContext(ctx, "SELECT status,total_amount,customer_id,converted_order_id,converted_contract_id FROM crm_quote WHERE id=? AND version=? FOR UPDATE", id, version).Scan(&status, &total, &customerID, &orderID, &contractID)
	if e != nil {
		return Quote{}, Conversion{}, e
	}
	q := Quote{ID: id, Status: status, TotalAmount: total, Version: version, ConvertedOrderID: orderID, ConvertedContractID: contractID}
	if target == QuoteConverted && status == QuoteConverted {
		return q, Conversion{orderID, contractID, fmt.Sprintf("SO-%d", orderID), fmt.Sprintf("CT-%d", contractID)}, nil
	}
	if e = TransitionQuote(&q, target, version); e != nil {
		return Quote{}, Conversion{}, e
	}
	if target == QuoteRejected {
		_, e = tx.ExecContext(ctx, "UPDATE crm_quote SET status=?,reject_reason=?,version=version+1 WHERE id=? AND version=?", target, reason, id, version)
	} else if target == QuoteConverted {
		orderNo := fmt.Sprintf("SO-%s", time.Now().Format("20060102150405.000"))
		result, insertErr := tx.ExecContext(ctx, "INSERT INTO crm_quote_order(quote_id,order_number,customer_id,amount) VALUES(?,?,?,?)", id, orderNo, customerID, total)
		if insertErr != nil {
			return Quote{}, Conversion{}, insertErr
		}
		orderID, e = result.LastInsertId()
		if e != nil {
			return Quote{}, Conversion{}, e
		}
		contractNo := fmt.Sprintf("CT-%s", time.Now().Format("20060102150405.000"))
		result, e = tx.ExecContext(ctx, "INSERT INTO crm_quote_contract(quote_id,contract_number,customer_id,amount) VALUES(?,?,?,?)", id, contractNo, customerID, total)
		if e != nil {
			return Quote{}, Conversion{}, e
		}
		contractID, e = result.LastInsertId()
		if e != nil {
			return Quote{}, Conversion{}, e
		}
		_, e = tx.ExecContext(ctx, "UPDATE crm_quote SET status=?,converted_order_id=?,converted_contract_id=?,version=version+1 WHERE id=? AND version=?", target, orderID, contractID, id, version)
	} else {
		_, e = tx.ExecContext(ctx, "UPDATE crm_quote SET status=?,version=version+1 WHERE id=? AND version=?", target, id, version)
	}
	if e != nil {
		return Quote{}, Conversion{}, e
	}
	if e = tx.Commit(); e != nil {
		return Quote{}, Conversion{}, e
	}
	q.Status = target
	q.Version = version + 1
	q.ConvertedOrderID = orderID
	q.ConvertedContractID = contractID
	return q, Conversion{orderID, contractID, fmt.Sprintf("SO-%d", orderID), fmt.Sprintf("CT-%d", contractID)}, nil
}

func (s MySQLStore) ActivityTaskCenter(ctx context.Context, filter TaskFilter) (ActivityTaskCenter, error) {
	center := ActivityTaskCenter{}
	where, args := "", []any{}
	if filter.Status != "" {
		where, args = " AND status=?", append(args, filter.Status)
	}
	if filter.Overdue {
		where += " AND status IN ('pending','in_progress') AND due_at < NOW(6)"
	}
	rows, err := s.db.QueryContext(ctx, `SELECT id,title,description,status,priority,due_at,completed_at,result,customer_id,opportunity_id
		FROM crm_sales_task WHERE deleted_at IS NULL`+where+` ORDER BY due_at IS NULL,due_at,id LIMIT 100`, args...)
	if err != nil {
		return center, err
	}
	defer rows.Close()
	for rows.Next() {
		var item SalesTask
		if err = rows.Scan(&item.ID, &item.Title, &item.Description, &item.Status, &item.Priority, &item.DueAt, &item.CompletedAt, &item.Result, &item.CustomerID, &item.OpportunityID); err != nil {
			return center, err
		}
		center.Tasks = append(center.Tasks, item)
	}
	if err = rows.Err(); err != nil {
		return center, err
	}
	rows, err = s.db.QueryContext(ctx, `SELECT id,activity_type,subject,content,occurred_at,duration_minutes,customer_id,opportunity_id
		FROM crm_sales_activity WHERE deleted_at IS NULL ORDER BY occurred_at DESC,id DESC LIMIT 100`)
	if err != nil {
		return center, err
	}
	defer rows.Close()
	for rows.Next() {
		var item SalesActivity
		if err = rows.Scan(&item.ID, &item.ActivityType, &item.Subject, &item.Content, &item.OccurredAt, &item.DurationMinutes, &item.CustomerID, &item.OpportunityID); err != nil {
			return center, err
		}
		center.Activities = append(center.Activities, item)
	}
	if err = rows.Err(); err != nil {
		return center, err
	}
	center.Opportunities, err = s.ListOpportunities(ctx)
	if len(center.Opportunities) > 100 {
		center.Opportunities = center.Opportunities[:100]
	}
	return center, err
}

func (s MySQLStore) CreateActivity(ctx context.Context, in ActivityInput) (SalesActivity, error) {
	if err := ValidateActivityInput(in); err != nil {
		return SalesActivity{}, err
	}
	occurredAt, err := parseOptionalTime(in.OccurredAt)
	if err != nil {
		return SalesActivity{}, err
	}
	if occurredAt == nil {
		now := time.Now()
		occurredAt = &now
	}
	var customerID int64
	if err = s.db.QueryRowContext(ctx, "SELECT customer_id FROM crm_opportunity WHERE id=?", in.OpportunityID).Scan(&customerID); err != nil {
		return SalesActivity{}, err
	}
	res, err := s.db.ExecContext(ctx, `INSERT INTO crm_sales_activity(activity_type,subject,content,occurred_at,duration_minutes,customer_id,opportunity_id)
		VALUES(?,?,?,?,?,?,?)`, in.ActivityType, in.Subject, in.Content, occurredAt, in.DurationMinutes, customerID, in.OpportunityID)
	if err != nil {
		return SalesActivity{}, err
	}
	id, err := res.LastInsertId()
	if err != nil {
		return SalesActivity{}, err
	}
	return SalesActivity{ID: id, ActivityType: in.ActivityType, Subject: in.Subject, Content: in.Content, OccurredAt: *occurredAt, DurationMinutes: in.DurationMinutes, CustomerID: customerID, OpportunityID: in.OpportunityID}, nil
}

func (s MySQLStore) CreateTask(ctx context.Context, in TaskInput) (SalesTask, error) {
	if in.Priority == "" {
		in.Priority = "normal"
	}
	if err := ValidateTaskInput(in); err != nil {
		return SalesTask{}, err
	}
	dueAt, err := parseOptionalTime(in.DueAt)
	if err != nil {
		return SalesTask{}, err
	}
	var customerID int64
	if err = s.db.QueryRowContext(ctx, "SELECT customer_id FROM crm_opportunity WHERE id=?", in.OpportunityID).Scan(&customerID); err != nil {
		return SalesTask{}, err
	}
	res, err := s.db.ExecContext(ctx, `INSERT INTO crm_sales_task(title,description,priority,due_at,customer_id,opportunity_id)
		VALUES(?,?,?,?,?,?)`, in.Title, in.Description, in.Priority, dueAt, customerID, in.OpportunityID)
	if err != nil {
		return SalesTask{}, err
	}
	id, err := res.LastInsertId()
	if err != nil {
		return SalesTask{}, err
	}
	return SalesTask{ID: id, Title: in.Title, Description: in.Description, Status: TaskPending, Priority: in.Priority, DueAt: dueAt, CustomerID: customerID, OpportunityID: in.OpportunityID}, nil
}

func (s MySQLStore) CompleteTask(ctx context.Context, id int64, result string) (SalesTask, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return SalesTask{}, err
	}
	defer tx.Rollback()
	var task SalesTask
	if err = tx.QueryRowContext(ctx, `SELECT id,title,description,status,priority,due_at,completed_at,result,customer_id,opportunity_id
		FROM crm_sales_task WHERE id=? AND deleted_at IS NULL FOR UPDATE`, id).Scan(&task.ID, &task.Title, &task.Description, &task.Status, &task.Priority, &task.DueAt, &task.CompletedAt, &task.Result, &task.CustomerID, &task.OpportunityID); err != nil {
		return SalesTask{}, err
	}
	if task.Status == TaskCancelled {
		return SalesTask{}, errors.New("已取消任务不能完成")
	}
	if task.Status != TaskCompleted {
		now := time.Now()
		if _, err = tx.ExecContext(ctx, "UPDATE crm_sales_task SET status=?,completed_at=?,result=?,updated_at=NOW(6) WHERE id=?", TaskCompleted, now, result, id); err != nil {
			return SalesTask{}, err
		}
		task.Status, task.CompletedAt, task.Result = TaskCompleted, &now, result
	}
	if err = tx.Commit(); err != nil {
		return SalesTask{}, err
	}
	return task, nil
}

var _ Store = MySQLStore{}
