package approvalprocess

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListPending(ctx context.Context, userID int64, filter Filter) ([]Pending, int, error) {
	where, args := " WHERE t.handler_id=? AND t.status='pending' AND r.status IN ('pending','in_review')", []any{userID}
	if filter.Search != "" {
		where += " AND (r.title LIKE ? OR r.content LIKE ? OR f.name LIKE ?)"
		term := "%" + filter.Search + "%"
		args = append(args, term, term, term)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM basedata_approval_task t INNER JOIN oa_approval_request r ON r.id=t.approval_id INNER JOIN basedata_approval_flow f ON f.id=r.flow_id"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, pendingSelect+where+" ORDER BY t.created_at ASC, t.id ASC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Pending{}
	for rows.Next() {
		var item Pending
		if err := rows.Scan(&item.TaskID, &item.ApprovalID, &item.Title, &item.FlowName, &item.TypeName, &item.StepName, &item.Content, &item.Status, &item.SubmitTime, &item.TaskCreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) Action(ctx context.Context, userID, approvalID int64, input ActionInput) (ActionResult, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return ActionResult{}, err
	}
	defer tx.Rollback()
	var taskID, stepID int64
	var stepOrder int
	err = tx.QueryRowContext(ctx, "SELECT t.id,t.step_id,s.step_order FROM basedata_approval_task t INNER JOIN basedata_approval_step s ON s.id=t.step_id INNER JOIN oa_approval_request r ON r.id=t.approval_id WHERE t.approval_id=? AND t.handler_id=? AND t.status='pending' AND r.status IN ('pending','in_review') ORDER BY t.created_at,t.id LIMIT 1 FOR UPDATE", approvalID, userID).Scan(&taskID, &stepID, &stepOrder)
	if err == sql.ErrNoRows {
		return ActionResult{}, ErrNotFound
	}
	if err != nil {
		return ActionResult{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE basedata_approval_task SET status='completed',result=?,comment=?,completed_at=NOW(6),updated_at=NOW(6) WHERE id=?", input.Action, input.Comment, taskID); err != nil {
		return ActionResult{}, err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO mimu_approval_record (approval_id,step_id,step_order,step_name,action,comment,handler_id,created_at) SELECT ?,s.id,s.step_order,s.step_name,?,?,?,NOW(6) FROM basedata_approval_step s WHERE s.id=?", approvalID, input.Action, input.Comment, userID, stepID); err != nil {
		return ActionResult{}, err
	}
	if input.Action == "reject" {
		if _, err = tx.ExecContext(ctx, "UPDATE basedata_approval_task SET status='cancelled',result='reject',completed_at=NOW(6),updated_at=NOW(6) WHERE approval_id=? AND status='pending'", approvalID); err != nil {
			return ActionResult{}, err
		}
		if _, err = tx.ExecContext(ctx, "UPDATE oa_approval_request SET status='rejected',current_step_id=NULL,complete_time=NOW(6),updated_at=NOW(6) WHERE id=?", approvalID); err != nil {
			return ActionResult{}, err
		}
		if err = tx.Commit(); err != nil {
			return ActionResult{}, err
		}
		return ActionResult{Status: "rejected", Message: "审批已驳回"}, nil
	}
	var nextStepID, nextHandlerID int64
	err = tx.QueryRowContext(ctx, "SELECT id,COALESCE(approver_id,0) FROM basedata_approval_step WHERE flow_id=(SELECT flow_id FROM oa_approval_request WHERE id=?) AND step_order>? ORDER BY step_order,id LIMIT 1", approvalID, stepOrder).Scan(&nextStepID, &nextHandlerID)
	if err == sql.ErrNoRows {
		if _, err = tx.ExecContext(ctx, "UPDATE oa_approval_request SET status='approved',current_step_id=NULL,complete_time=NOW(6),updated_at=NOW(6) WHERE id=?", approvalID); err != nil {
			return ActionResult{}, err
		}
		if err = tx.Commit(); err != nil {
			return ActionResult{}, err
		}
		return ActionResult{Status: "approved", Message: "审批已通过"}, nil
	}
	if err != nil {
		return ActionResult{}, err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO basedata_approval_task (approval_id,step_id,handler_id,status,created_at,updated_at) VALUES (?,?,NULLIF(?,0),'pending',NOW(6),NOW(6))", approvalID, nextStepID, nextHandlerID); err != nil {
		return ActionResult{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE oa_approval_request SET status='in_review',current_step_id=?,updated_at=NOW(6) WHERE id=?", nextStepID, approvalID); err != nil {
		return ActionResult{}, err
	}
	if err = tx.Commit(); err != nil {
		return ActionResult{}, err
	}
	return ActionResult{Status: "in_review", Message: "当前节点已通过，已流转下一节点"}, nil
}

func (s MySQLStore) Records(ctx context.Context, _ int64, approvalID int64) ([]Record, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,approval_id,step_name,action,comment,COALESCE(handler_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM mimu_approval_record WHERE approval_id=? ORDER BY created_at,id", approvalID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Record{}
	for rows.Next() {
		var item Record
		if err := rows.Scan(&item.ID, &item.ApprovalID, &item.StepName, &item.Action, &item.Comment, &item.HandlerID, &item.CreatedAt); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	if items == nil {
		var exists int
		if err := s.db.QueryRowContext(ctx, "SELECT 1 FROM oa_approval_request WHERE id=? AND is_deleted=0 AND deleted_at IS NULL", approvalID).Scan(&exists); err != nil {
			if err == sql.ErrNoRows {
				return nil, ErrNotFound
			}
			return nil, err
		}
	}
	return items, nil
}

const pendingSelect = "SELECT t.id,r.id,r.title,COALESCE(f.name,''),COALESCE(pt.name,''),s.step_name,r.content,r.status,DATE_FORMAT(r.submit_time,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(t.created_at,'%Y-%m-%d %H:%i:%s') FROM basedata_approval_task t INNER JOIN oa_approval_request r ON r.id=t.approval_id INNER JOIN basedata_approval_flow f ON f.id=r.flow_id LEFT JOIN basedata_approval_type pt ON pt.id=f.approval_type_id INNER JOIN basedata_approval_step s ON s.id=t.step_id"

var _ Store = MySQLStore{}
