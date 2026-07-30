package inventorystockcheck

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

var ErrInvalidStatus = errors.New("invalid stock-check status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, filter Filter) ([]Order, error) {
	q := "SELECT c.id,c.code,w.name,c.status FROM inventory_stock_check c JOIN inventory_warehouse w ON w.id=c.warehouse_id"
	args := []any{}
	if filter.Status > 0 {
		q += " WHERE c.status=?"
		args = append(args, filter.Status)
	}
	rows, e := s.db.QueryContext(ctx, q+" ORDER BY c.create_time DESC", args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Order{}
	for rows.Next() {
		var x Order
		if e = rows.Scan(&x.ID, &x.Code, &x.WarehouseName, &x.Status); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Order, error) {
	var x Order
	e := s.db.QueryRowContext(ctx, "SELECT c.id,c.code,w.name,c.status FROM inventory_stock_check c JOIN inventory_warehouse w ON w.id=c.warehouse_id WHERE c.id=?", id).Scan(&x.ID, &x.Code, &x.WarehouseName, &x.Status)
	if e != nil {
		return x, e
	}
	rows, e := s.db.QueryContext(ctx, "SELECT item_id,COALESCE(location_id,0),batch_number,system_quantity,actual_quantity,difference,unit_cost FROM inventory_stock_check_item WHERE stock_check_id=?", id)
	if e != nil {
		return x, e
	}
	defer rows.Close()
	for rows.Next() {
		var l Line
		if e = rows.Scan(&l.ItemID, &l.LocationID, &l.BatchNumber, &l.SystemQuantity, &l.ActualQuantity, &l.Difference, &l.UnitCost); e != nil {
			return x, e
		}
		x.Items = append(x.Items, l)
	}
	return x, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return 0, e
	}
	defer tx.Rollback()
	r, e := tx.ExecContext(ctx, "INSERT INTO inventory_stock_check(code,check_type,warehouse_id,total_items,checked_items,status)VALUES(?,?,?,?,0,1)", "CK"+time.Now().Format("20060102150405.000"), input.CheckType, input.WarehouseID, len(input.Items))
	if e != nil {
		return 0, e
	}
	id, _ := r.LastInsertId()
	for _, l := range input.Items {
		if _, e = tx.ExecContext(ctx, "INSERT INTO inventory_stock_check_item(stock_check_id,item_id,location_id,batch_number,system_quantity,actual_quantity,difference,unit_cost,difference_amount,status)VALUES(?,?,?,?,?,?,?,?,?,2)", id, l.ItemID, nilID(l.LocationID), l.BatchNumber, l.SystemQuantity, l.ActualQuantity, l.Difference, l.UnitCost, l.Difference*l.UnitCost); e != nil {
			return 0, e
		}
	}
	return id, tx.Commit()
}
func (s MySQLStore) Complete(ctx context.Context, id, actor int64) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	var code string
	var warehouse int64
	var status int
	if e = tx.QueryRowContext(ctx, "SELECT code,warehouse_id,status FROM inventory_stock_check WHERE id=? FOR UPDATE", id).Scan(&code, &warehouse, &status); e != nil {
		return e
	}
	if status != 1 && status != 2 {
		return ErrInvalidStatus
	}
	rows, e := tx.QueryContext(ctx, "SELECT item_id,location_id,batch_number,system_quantity,actual_quantity,difference,unit_cost FROM inventory_stock_check_item WHERE stock_check_id=?", id)
	if e != nil {
		return e
	}
	defer rows.Close()
	for rows.Next() {
		var item, loc sql.NullInt64
		var batch string
		var system, actual, diff, cost float64
		if e = rows.Scan(&item, &loc, &batch, &system, &actual, &diff, &cost); e != nil {
			return e
		}
		var inventoryID int64
		var locked float64
		e = tx.QueryRowContext(ctx, "SELECT id,locked_quantity FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND location_id <=> ? AND batch_number=? FOR UPDATE", item.Int64, warehouse, nilID(loc.Int64), batch).Scan(&inventoryID, &locked)
		if e == sql.ErrNoRows {
			if actual < 0 {
				return ErrInvalidStatus
			}
			r, x := tx.ExecContext(ctx, "INSERT INTO inventory_inventory(item_id,warehouse_id,location_id,batch_number,quantity,locked_quantity,available_quantity,unit_cost,total_cost,last_movement_date)VALUES(?,?,?,?,?,?,?,?,?,?)", item.Int64, warehouse, nilID(loc.Int64), batch, actual, 0, actual, cost, actual*cost, time.Now())
			if x != nil {
				return x
			}
			inventoryID, _ = r.LastInsertId()
		} else if e != nil {
			return e
		} else if actual < locked {
			return ErrInvalidStatus
		} else {
			if _, e = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,unit_cost=?,total_cost=?,last_movement_date=? WHERE id=?", actual, actual-locked, cost, actual*cost, time.Now(), inventoryID); e != nil {
				return e
			}
		}
		if _, e = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('adjustment',?,?,?,?,?,?,?,?,?,'StockCheck',?,?,?,'盘点调整')", code, item.Int64, warehouse, nilID(loc.Int64), batch, diff, cost, diff*cost, system, actual, id, code, nilID(actor)); e != nil {
			return e
		}
	}
	if e = rows.Err(); e != nil {
		return e
	}
	r, e := tx.ExecContext(ctx, "UPDATE inventory_stock_check SET status=3,checked_items=total_items,complete_time=? WHERE id=? AND status IN (1,2)", time.Now(), id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrInvalidStatus
	}
	return tx.Commit()
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
