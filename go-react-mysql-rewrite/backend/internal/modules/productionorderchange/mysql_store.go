package productionorderchange

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"
)

var ErrInvalidStatus = errors.New("invalid production order change status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context) ([]Change, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT c.id,c.code,c.production_plan_id,p.name,c.change_type,c.change_reason,c.old_value,c.new_value,c.status,
		DATE_FORMAT(c.create_time,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(c.approved_time,'%Y-%m-%d %H:%i:%s'),''),COALESCE(DATE_FORMAT(c.executed_time,'%Y-%m-%d %H:%i:%s'),'')
		FROM production_order_change c JOIN production_plan p ON p.id=c.production_plan_id ORDER BY c.create_time DESC,c.id DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Change{}
	for rows.Next() {
		var item Change
		var oldValue, newValue []byte
		if err = rows.Scan(&item.ID, &item.Code, &item.ProductionPlanID, &item.ProductionPlanName, &item.ChangeType, &item.ChangeReason, &oldValue, &newValue, &item.Status, &item.CreateTime, &item.ApprovedTime, &item.ExecutedTime); err != nil {
			return nil, err
		}
		item.OldValue = decodeValue(oldValue)
		item.NewValue = decodeValue(newValue)
		item.StatusDisplay = statusDisplay(item.Status)
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	oldValue, err := json.Marshal(input.OldValue)
	if err != nil {
		return 0, err
	}
	newValue, err := json.Marshal(input.NewValue)
	if err != nil {
		return 0, err
	}
	code := "POC" + time.Now().Format("20060102150405.000")
	result, err := s.db.ExecContext(ctx, `INSERT INTO production_order_change(code,production_plan_id,change_type,change_reason,old_value,new_value,status,create_time,update_time)
		VALUES(?,?,?,?,?,?,1,NOW(6),NOW(6))`, code, input.ProductionPlanID, input.ChangeType, input.ChangeReason, oldValue, newValue)
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}

func (s MySQLStore) Transition(ctx context.Context, id int64, action string) error {
	if action == "review" {
		return change(ctx, s.db, "UPDATE production_order_change SET status=2,approved_time=NOW(6),update_time=NOW(6) WHERE id=? AND status=1", id)
	}
	if action != "execute" {
		return ErrInvalidStatus
	}
	return s.execute(ctx, id)
}

func (s MySQLStore) execute(ctx context.Context, id int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var planID int64
	var changeType string
	var reason string
	var rawNewValue []byte
	err = tx.QueryRowContext(ctx, "SELECT production_plan_id,change_type,change_reason,new_value FROM production_order_change WHERE id=? AND status=2 FOR UPDATE", id).Scan(&planID, &changeType, &reason, &rawNewValue)
	if err != nil {
		return err
	}
	newValue := decodeValue(rawNewValue)
	if err = apply(ctx, tx, planID, changeType, reason, newValue); err != nil {
		return err
	}
	if err = changeTx(ctx, tx, "UPDATE production_order_change SET status=3,executed_time=NOW(6),update_time=NOW(6) WHERE id=? AND status=2", id); err != nil {
		return err
	}
	return tx.Commit()
}

func apply(ctx context.Context, tx *sql.Tx, planID int64, changeType, reason string, value map[string]any) error {
	switch changeType {
	case "quantity":
		quantity, ok := number(value["quantity"])
		if !ok || quantity <= 0 {
			return errors.New("quantity must be positive")
		}
		_, err := tx.ExecContext(ctx, "UPDATE production_plan SET quantity=?,update_time=NOW(6) WHERE id=?", quantity, planID)
		return err
	case "date":
		start, end, err := changedDates(value)
		if err != nil {
			return err
		}
		if start != "" && end != "" && start > end {
			return errors.New("end date before start date")
		}
		if start == "" && end == "" {
			return errors.New("date change is empty")
		}
		if start == "" {
			_, err = tx.ExecContext(ctx, "UPDATE production_plan SET plan_end_date=?,update_time=NOW(6) WHERE id=?", end, planID)
		} else if end == "" {
			_, err = tx.ExecContext(ctx, "UPDATE production_plan SET plan_start_date=?,update_time=NOW(6) WHERE id=?", start, planID)
		} else {
			_, err = tx.ExecContext(ctx, "UPDATE production_plan SET plan_start_date=?,plan_end_date=?,update_time=NOW(6) WHERE id=?", start, end, planID)
		}
		return err
	case "spec":
		specs, ok := value["specs"].(string)
		if !ok || strings.TrimSpace(specs) == "" {
			return errors.New("spec is empty")
		}
		result, err := tx.ExecContext(ctx, "UPDATE contract_product cp JOIN production_plan p ON p.product_id=cp.id SET cp.specs=? WHERE p.id=?", specs, planID)
		return changed(result, err)
	case "other":
		detail, ok := value["value"].(string)
		if !ok || strings.TrimSpace(detail) == "" {
			return errors.New("change detail is empty")
		}
		note := fmt.Sprintf("[%s] 订单变更：%s", time.Now().Format("2006-01-02 15:04"), detail)
		_, err := tx.ExecContext(ctx, "UPDATE production_plan SET description=TRIM(CONCAT_WS('\\n',NULLIF(description,''),?)),update_time=NOW(6) WHERE id=?", note, planID)
		return err
	default:
		return errors.New("unsupported change type")
	}
}

func changedDates(value map[string]any) (string, string, error) {
	start, err := optionalDate(value["plan_start_date"])
	if err != nil {
		return "", "", err
	}
	end, err := optionalDate(value["plan_end_date"])
	return start, end, err
}

func optionalDate(value any) (string, error) {
	if value == nil {
		return "", nil
	}
	text, ok := value.(string)
	if !ok || text == "" {
		return "", errors.New("invalid date")
	}
	_, err := time.Parse("2006-01-02", text)
	return text, err
}

func number(value any) (float64, bool) {
	switch value := value.(type) {
	case float64:
		return value, true
	case string:
		parsed, err := strconv.ParseFloat(value, 64)
		return parsed, err == nil
	default:
		return 0, false
	}
}

func decodeValue(value []byte) map[string]any {
	result := map[string]any{}
	_ = json.Unmarshal(value, &result)
	return result
}

func change(ctx context.Context, db *sql.DB, query string, id int64) error {
	result, err := db.ExecContext(ctx, query, id)
	return changed(result, err)
}
func changeTx(ctx context.Context, tx *sql.Tx, query string, id int64) error {
	result, err := tx.ExecContext(ctx, query, id)
	return changed(result, err)
}
func changed(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func statusDisplay(status int) string {
	return map[int]string{Pending: "待审核", Reviewed: "已审核", Executed: "已执行", Rejected: "已拒绝"}[status]
}

var _ Store = MySQLStore{}
