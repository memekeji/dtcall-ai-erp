package productionmaterialrequest

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"
)

var ErrInvalidStatus = errors.New("invalid material request status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context) ([]Request, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT r.id,r.code,r.production_plan_id,COALESCE(p.name,''),COALESCE(r.production_task_id,0),COALESCE(t.code,''),DATE_FORMAT(r.request_date,'%Y-%m-%d'),r.status,r.total_amount,r.description FROM production_material_request r JOIN production_plan p ON p.id=r.production_plan_id LEFT JOIN production_task t ON t.id=r.production_task_id ORDER BY r.create_time DESC,r.id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Request{}
	for rows.Next() {
		var value Request
		if err = rows.Scan(&value.ID, &value.Code, &value.ProductionPlanID, &value.ProductionPlanName, &value.ProductionTaskID, &value.ProductionTaskCode, &value.RequestDate, &value.Status, &value.TotalAmount, &value.Description); err != nil {
			return nil, err
		}
		value.StatusDisplay = statusDisplay(value.Status)
		value.Items, err = s.listItems(ctx, value.ID)
		if err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}

func (s MySQLStore) listItems(ctx context.Context, requestID int64) ([]Item, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,item_id,COALESCE(bom_item_id,0),material_name,material_code,specification,unit,request_quantity,issued_quantity,unit_cost,amount,remark FROM production_material_request_item WHERE material_request_id=? ORDER BY id", requestID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Item{}
	for rows.Next() {
		var item Item
		if err = rows.Scan(&item.ID, &item.ItemID, &item.BOMItemID, &item.MaterialName, &item.MaterialCode, &item.Specification, &item.Unit, &item.RequestQuantity, &item.IssuedQuantity, &item.UnitCost, &item.Amount, &item.Remark); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	code := input.Code
	if code == "" {
		code = "REQ-" + time.Now().Format("20060102150405.000")
	}
	date := input.RequestDate
	if date == "" {
		date = time.Now().Format("2006-01-02")
	}
	total := 0.0
	items := make([]Item, len(input.Items))
	for index, line := range input.Items {
		item, err := resolveItem(ctx, tx, line)
		if err != nil {
			return 0, err
		}
		items[index], total = item, total+item.Amount
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO production_material_request(code,production_plan_id,production_task_id,request_date,status,total_amount,description,create_time,update_time) VALUES(?,?,?,?,1,?,?,NOW(6),NOW(6))", code, input.ProductionPlanID, nullableID(input.ProductionTaskID), date, total, input.Description)
	if err != nil {
		return 0, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return 0, err
	}
	for _, item := range items {
		_, err = tx.ExecContext(ctx, "INSERT INTO production_material_request_item(material_request_id,item_id,bom_item_id,material_name,material_code,specification,unit,request_quantity,issued_quantity,unit_cost,amount,remark) VALUES(?,?,?,?,?,?,?,?,0,?,?,?)", id, item.ItemID, nullableID(item.BOMItemID), item.MaterialName, item.MaterialCode, item.Specification, item.Unit, item.RequestQuantity, item.UnitCost, item.Amount, item.Remark)
		if err != nil {
			return 0, err
		}
	}
	if err = tx.Commit(); err != nil {
		return 0, err
	}
	return id, nil
}

func (s MySQLStore) Transition(ctx context.Context, id int64, action string) error {
	var result sql.Result
	var err error
	switch action {
	case "review":
		result, err = s.db.ExecContext(ctx, "UPDATE production_material_request SET status=2,update_time=NOW(6) WHERE id=? AND status=1", id)
	case "cancel":
		result, err = s.db.ExecContext(ctx, "UPDATE production_material_request SET status=5,update_time=NOW(6) WHERE id=? AND status IN (1,2)", id)
	default:
		return ErrInvalidStatus
	}
	if err != nil {
		return err
	}
	changed, err := result.RowsAffected()
	if err != nil || changed != 1 {
		return ErrInvalidStatus
	}
	return nil
}

func resolveItem(ctx context.Context, tx *sql.Tx, line Item) (Item, error) {
	var code, name, unit string
	if err := tx.QueryRowContext(ctx, "SELECT code,name,unit FROM inventory_item WHERE id=? AND status=1", line.ItemID).Scan(&code, &name, &unit); err != nil {
		return Item{}, err
	}
	line.MaterialCode, line.MaterialName = code, name
	if line.Unit == "" {
		line.Unit = unit
	}
	line.Amount = line.RequestQuantity * line.UnitCost
	return line, nil
}

func nullableID(id int64) any {
	if id > 0 {
		return id
	}
	return nil
}

func statusDisplay(status int) string {
	switch status {
	case Pending:
		return "待审核"
	case Reviewed:
		return "已审核"
	case Issued:
		return "已领料"
	case Rejected:
		return "已拒绝"
	case Cancelled:
		return "已取消"
	default:
		return fmt.Sprintf("状态%d", status)
	}
}

var _ Store = MySQLStore{}
