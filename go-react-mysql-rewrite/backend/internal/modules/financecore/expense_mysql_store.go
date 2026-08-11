package financecore

import (
	"context"
	"database/sql"
	"encoding/json"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context, u int64, q string) ([]Expense, int, error) {
	w, a := " WHERE admin_id=?", []any{u}
	if q != "" {
		w += " AND code LIKE ?"
		a = append(a, "%"+q+"%")
	}
	var n int
	if e := s.db.QueryRowContext(c, "SELECT COUNT(*) FROM finance_expense"+w, a...).Scan(&n); e != nil {
		return nil, 0, e
	}
	rows, e := s.db.QueryContext(c, "SELECT id,code,CAST(cost AS CHAR),income_month,expense_time,remark,check_status FROM finance_expense"+w+" ORDER BY create_time DESC", a...)
	if e != nil {
		return nil, 0, e
	}
	defer rows.Close()
	x := []Expense{}
	for rows.Next() {
		var v Expense
		if e = rows.Scan(&v.ID, &v.Code, &v.Cost, &v.IncomeMonth, &v.ExpenseTime, &v.Remark, &v.CheckStatus); e != nil {
			return nil, 0, e
		}
		x = append(x, v)
	}
	return x, n, rows.Err()
}
func (s MySQLStore) Create(c context.Context, u int64, v Input) (Expense, error) {
	code := "BX" + time.Now().Format("20060102150405")
	r, e := s.db.ExecContext(c, "INSERT INTO finance_expense(code,admin_id,cost,income_month,expense_time,remark,create_time)VALUES(?,?,?,?,?,?,UNIX_TIMESTAMP())", code, u, v.Cost, v.IncomeMonth, v.ExpenseTime, v.Remark)
	if e != nil {
		return Expense{}, e
	}
	id, e := r.LastInsertId()
	return Expense{ID: id, Code: code}, e
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	_, e := s.db.ExecContext(c, "UPDATE finance_expense SET cost=?,income_month=?,expense_time=?,remark=? WHERE id=?", v.Cost, v.IncomeMonth, v.ExpenseTime, v.Remark, id)
	return e
}
func (s MySQLStore) Delete(c context.Context, id int64) error {
	_, e := s.db.ExecContext(c, "DELETE FROM finance_expense WHERE id=?", id)
	return e
}

func (s MySQLStore) SubmitExpenseApproval(ctx context.Context, userID, expenseID int64) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	var expense expenseApproval
	err = tx.QueryRowContext(ctx, "SELECT id,code,admin_id,check_status,COALESCE(approval_id,0) FROM finance_expense WHERE id=? FOR UPDATE", expenseID).Scan(&expense.ID, &expense.Code, &expense.AdminID, &expense.CheckStatus, &expense.ApprovalID)
	if err == sql.ErrNoRows {
		return 0, ErrExpenseNotFound
	}
	if err != nil {
		return 0, err
	}
	if expense.AdminID != userID {
		return 0, ErrExpenseApprovalForbidden
	}
	if expense.CheckStatus != 0 && expense.CheckStatus != 3 && expense.CheckStatus != 4 {
		return 0, ErrExpenseInvalidStatus
	}
	flow, err := expenseFlow(ctx, tx)
	if err != nil {
		return 0, err
	}
	content, _ := json.Marshal(map[string]any{"business_type": "reimbursement", "business_id": expense.ID})
	if expense.ApprovalID == 0 {
		result, execErr := tx.ExecContext(ctx, "INSERT INTO oa_approval_request (title,content,applicant_id,flow_id,current_step_id,status,attachments,created_at,updated_at,submit_time,is_deleted) VALUES (?,?,?,?,?,'in_review','[]',NOW(6),NOW(6),NOW(6),0)", "费用报销审批："+expense.Code, string(content), userID, flow.ID, flow.StepID)
		if execErr != nil {
			return 0, execErr
		}
		expense.ApprovalID, err = result.LastInsertId()
		if err != nil {
			return 0, err
		}
	} else {
		var exists int
		if err = tx.QueryRowContext(ctx, "SELECT 1 FROM oa_approval_request WHERE id=? AND is_deleted=0 AND deleted_at IS NULL FOR UPDATE", expense.ApprovalID).Scan(&exists); err == sql.ErrNoRows {
			return 0, ErrExpenseApprovalNotFound
		}
		if err != nil {
			return 0, err
		}
		if _, err = tx.ExecContext(ctx, "UPDATE basedata_approval_task SET status='cancelled',result='resubmit',completed_at=NOW(6),updated_at=NOW(6) WHERE approval_id=? AND status='pending'", expense.ApprovalID); err != nil {
			return 0, err
		}
		if _, err = tx.ExecContext(ctx, "UPDATE oa_approval_request SET title=?,content=?,applicant_id=?,flow_id=?,current_step_id=?,status='in_review',complete_time=NULL,updated_at=NOW(6),submit_time=NOW(6) WHERE id=?", "费用报销审批："+expense.Code, string(content), userID, flow.ID, flow.StepID, expense.ApprovalID); err != nil {
			return 0, err
		}
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO basedata_approval_task (approval_id,step_id,handler_id,status,created_at,updated_at) VALUES (?,?,NULLIF(?,0),'pending',NOW(6),NOW(6))", expense.ApprovalID, flow.StepID, flow.HandlerID); err != nil {
		return 0, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE finance_expense SET approval_id=?,check_status=1,check_flow_id=?,check_step_sort=?,check_uids=?,check_last_uid=?,check_history_uids='',check_time=0 WHERE id=?", expense.ApprovalID, flow.ID, flow.StepOrder, nullableExpenseUser(flow.HandlerID), userID, expense.ID); err != nil {
		return 0, err
	}
	if err = tx.Commit(); err != nil {
		return 0, err
	}
	return expense.ApprovalID, nil
}

func (s MySQLStore) ProcessExpenseApproval(ctx context.Context, userID, expenseID int64, action, notes string) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var approvalID int64
	if err = tx.QueryRowContext(ctx, "SELECT COALESCE(approval_id,0) FROM finance_expense WHERE id=? FOR UPDATE", expenseID).Scan(&approvalID); err == sql.ErrNoRows {
		return ErrExpenseNotFound
	}
	if err != nil {
		return err
	}
	if approvalID == 0 {
		return ErrExpenseApprovalNotFound
	}
	var approvalExists int
	if err = tx.QueryRowContext(ctx, "SELECT 1 FROM oa_approval_request WHERE id=? AND is_deleted=0 AND deleted_at IS NULL FOR UPDATE", approvalID).Scan(&approvalExists); err == sql.ErrNoRows {
		return ErrExpenseApprovalNotFound
	}
	if err != nil {
		return err
	}
	var taskID, stepID int64
	var stepOrder int
	err = tx.QueryRowContext(ctx, "SELECT t.id,t.step_id,s.step_order FROM basedata_approval_task t INNER JOIN basedata_approval_step s ON s.id=t.step_id INNER JOIN oa_approval_request r ON r.id=t.approval_id WHERE t.approval_id=? AND t.handler_id=? AND t.status='pending' AND r.status IN ('pending','in_review') ORDER BY t.created_at,t.id LIMIT 1 FOR UPDATE", approvalID, userID).Scan(&taskID, &stepID, &stepOrder)
	if err == sql.ErrNoRows {
		return ErrExpenseApprovalForbidden
	}
	if err != nil {
		return err
	}
	if action != "approve" && action != "reject" {
		return ErrExpenseApprovalForbidden
	}
	if _, err = tx.ExecContext(ctx, "UPDATE basedata_approval_task SET status='completed',result=?,comment=?,completed_at=NOW(6),updated_at=NOW(6) WHERE id=?", action, notes, taskID); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO mimu_approval_record (approval_id,step_id,step_order,step_name,action,comment,handler_id,created_at) SELECT ?,s.id,s.step_order,s.step_name,?,?,?,NOW(6) FROM basedata_approval_step s WHERE s.id=?", approvalID, action, notes, userID, stepID); err != nil {
		return err
	}
	if action == "reject" {
		if _, err = tx.ExecContext(ctx, "UPDATE basedata_approval_task SET status='cancelled',result='reject',completed_at=NOW(6),updated_at=NOW(6) WHERE approval_id=? AND status='pending'", approvalID); err != nil {
			return err
		}
		if _, err = tx.ExecContext(ctx, "UPDATE oa_approval_request SET status='rejected',current_step_id=NULL,complete_time=NOW(6),updated_at=NOW(6) WHERE id=?", approvalID); err != nil {
			return err
		}
		if _, err = tx.ExecContext(ctx, "UPDATE finance_expense SET check_status=3,check_step_sort=0,check_uids='',check_last_uid=?,check_history_uids=CONCAT_WS(',',NULLIF(check_history_uids,''),?) WHERE id=?", userID, userID, expenseID); err != nil {
			return err
		}
		return tx.Commit()
	}
	var nextStepID, nextHandlerID int64
	var nextStepOrder int
	err = tx.QueryRowContext(ctx, "SELECT id,COALESCE(approver_id,0),step_order FROM basedata_approval_step WHERE flow_id=(SELECT flow_id FROM oa_approval_request WHERE id=?) AND step_order>? ORDER BY step_order,id LIMIT 1", approvalID, stepOrder).Scan(&nextStepID, &nextHandlerID, &nextStepOrder)
	if err == sql.ErrNoRows {
		if _, err = tx.ExecContext(ctx, "UPDATE oa_approval_request SET status='approved',current_step_id=NULL,complete_time=NOW(6),updated_at=NOW(6) WHERE id=?", approvalID); err != nil {
			return err
		}
		if _, err = tx.ExecContext(ctx, "UPDATE finance_expense SET check_status=2,check_step_sort=0,check_uids='',check_last_uid=?,check_history_uids=CONCAT_WS(',',NULLIF(check_history_uids,''),?),check_time=UNIX_TIMESTAMP() WHERE id=?", userID, userID, expenseID); err != nil {
			return err
		}
		return tx.Commit()
	}
	if err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO basedata_approval_task (approval_id,step_id,handler_id,status,created_at,updated_at) VALUES (?,?,NULLIF(?,0),'pending',NOW(6),NOW(6))", approvalID, nextStepID, nextHandlerID); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE oa_approval_request SET status='in_review',current_step_id=?,updated_at=NOW(6) WHERE id=?", nextStepID, approvalID); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE finance_expense SET check_status=1,check_step_sort=?,check_uids=?,check_last_uid=?,check_history_uids=CONCAT_WS(',',NULLIF(check_history_uids,''),?) WHERE id=?", nextStepOrder, nullableExpenseUser(nextHandlerID), userID, userID, expenseID); err != nil {
		return err
	}
	return tx.Commit()
}

type expenseApproval struct {
	ID, AdminID, ApprovalID int64
	Code                    string
	CheckStatus             int
}

type expenseApprovalFlow struct {
	ID, StepID, HandlerID int64
	StepOrder             int
}

func expenseFlow(ctx context.Context, tx *sql.Tx) (expenseApprovalFlow, error) {
	var flow expenseApprovalFlow
	err := tx.QueryRowContext(ctx, "SELECT f.id,s.id,COALESCE(s.approver_id,0),s.step_order FROM basedata_approval_flow f INNER JOIN basedata_approval_step s ON s.flow_id=f.id WHERE f.is_active=1 AND (f.business_key='reimbursement' OR f.code='DEFAULT_REIMBURSEMENT') ORDER BY s.step_order,s.id LIMIT 1 FOR UPDATE").Scan(&flow.ID, &flow.StepID, &flow.HandlerID, &flow.StepOrder)
	if err == sql.ErrNoRows {
		return expenseApprovalFlow{}, ErrExpenseApprovalFlowNotFound
	}
	return flow, err
}

func nullableExpenseUser(userID int64) any {
	if userID < 1 {
		return ""
	}
	return userID
}

var _ Store = MySQLStore{}
var _ ExpenseApprovalStore = MySQLStore{}
