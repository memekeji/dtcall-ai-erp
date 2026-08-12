package inventorycost

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

var ErrInvalidStatus = errors.New("invalid cost adjustment status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context) ([]Adjustment, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT a.id,a.code,a.inventory_id,i.name,w.name,v.batch_number,a.before_unit_cost,a.new_unit_cost,a.quantity,a.adjustment_amount,a.status,a.remark,DATE_FORMAT(a.create_time,'%Y-%m-%d %H:%i:%s') FROM inventory_cost_adjustment a JOIN inventory_inventory v ON v.id=a.inventory_id JOIN inventory_item i ON i.id=v.item_id JOIN inventory_warehouse w ON w.id=v.warehouse_id ORDER BY a.create_time DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Adjustment{}
	for rows.Next() {
		var item Adjustment
		if err = rows.Scan(&item.ID, &item.Code, &item.InventoryID, &item.ItemName, &item.WarehouseName, &item.BatchNumber, &item.BeforeUnitCost, &item.NewUnitCost, &item.Quantity, &item.AdjustmentAmount, &item.Status, &item.Remark, &item.CreateTime); err != nil {
			return nil, err
		}
		item.StatusDisplay = statusDisplay(item.Status)
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, input Input, actor int64) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	var cost, quantity float64
	if err = tx.QueryRowContext(ctx, "SELECT unit_cost,quantity FROM inventory_inventory WHERE id=? FOR UPDATE", input.InventoryID).Scan(&cost, &quantity); err != nil {
		return 0, err
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO inventory_cost_adjustment(code,inventory_id,before_unit_cost,new_unit_cost,quantity,adjustment_amount,status,creator_id,remark) VALUES(?,?,?,?,?,?,'pending',?,?)", "COST"+time.Now().Format("20060102150405.000"), input.InventoryID, cost, input.NewUnitCost, quantity, (input.NewUnitCost-cost)*quantity, nilID(actor), input.Remark)
	if err != nil {
		return 0, err
	}
	id, _ := result.LastInsertId()
	return id, tx.Commit()
}
func (s MySQLStore) Approve(ctx context.Context, id, actor int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var code string
	var inventoryID int64
	var beforeCost, nextCost, originalQuantity float64
	var status string
	if err = tx.QueryRowContext(ctx, "SELECT code,inventory_id,before_unit_cost,new_unit_cost,quantity,status FROM inventory_cost_adjustment WHERE id=? FOR UPDATE", id).Scan(&code, &inventoryID, &beforeCost, &nextCost, &originalQuantity, &status); err != nil {
		return err
	}
	if status != "pending" {
		return ErrInvalidStatus
	}
	var itemID, warehouseID int64
	var locationID sql.NullInt64
	var batch string
	var currentCost, quantity float64
	if err = tx.QueryRowContext(ctx, "SELECT item_id,warehouse_id,location_id,batch_number,unit_cost,quantity FROM inventory_inventory WHERE id=? FOR UPDATE", inventoryID).Scan(&itemID, &warehouseID, &locationID, &batch, &currentCost, &quantity); err != nil {
		return err
	}
	if currentCost != beforeCost {
		return ErrInvalidStatus
	}
	adjustment := (nextCost - currentCost) * quantity
	if _, err = tx.ExecContext(ctx, "UPDATE inventory_inventory SET unit_cost=?,total_cost=?,last_movement_date=? WHERE id=?", nextCost, nextCost*quantity, time.Now(), inventoryID); err != nil {
		return err
	}
	result, err := tx.ExecContext(ctx, "UPDATE inventory_cost_adjustment SET quantity=?,adjustment_amount=?,status='approved',approver_id=?,approve_time=? WHERE id=? AND status='pending'", quantity, adjustment, nilID(actor), time.Now(), id)
	if err != nil {
		return err
	}
	updated, _ := result.RowsAffected()
	if updated == 0 {
		return ErrInvalidStatus
	}
	_, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('adjustment',?,?,?,?,?,?,?,?,?,'InventoryCostAdjustment',?,?,?,'库存批次成本审批调整')", code, itemID, warehouseID, nilID(locationID.Int64), batch, 0, nextCost, adjustment, quantity, quantity, id, code, nilID(actor))
	if err != nil {
		return err
	}
	return tx.Commit()
}
func nilID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}

var _ Store = MySQLStore{}
