package inventorystockin

import (
	"context"
	"database/sql"
	"fmt"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }

const listQuery = "SELECT s.id,s.code,s.stock_in_type,s.warehouse_id,w.name,COALESCE(s.supplier_id,0),COALESCE(p.name,''),s.total_amount,s.total_quantity,s.status,COALESCE(c.name,''),COALESCE(DATE_FORMAT(s.check_time,'%Y-%m-%d %H:%i:%s'),''),COALESCE(k.name,''),COALESCE(DATE_FORMAT(s.stock_time,'%Y-%m-%d %H:%i:%s'),''),DATE_FORMAT(s.create_time,'%Y-%m-%d %H:%i:%s'),s.remark FROM inventory_stock_in s JOIN inventory_warehouse w ON w.id=s.warehouse_id LEFT JOIN basedata_supplier p ON p.id=s.supplier_id LEFT JOIN mimu_admin c ON c.id=s.checker_id LEFT JOIN mimu_admin k ON k.id=s.stocker_id"

func (s MySQLStore) List(ctx context.Context, f ListFilter) ([]Order, error) {
	q, args := listQuery, []any{}
	clauses := []string{}
	if f.Status > 0 {
		clauses = append(clauses, "s.status=?")
		args = append(args, f.Status)
	}
	if f.StockInType != "" {
		clauses = append(clauses, "s.stock_in_type=?")
		args = append(args, f.StockInType)
	}
	if len(clauses) > 0 {
		q += " WHERE " + strings.Join(clauses, " AND ")
	}
	rows, e := s.db.QueryContext(ctx, q+" ORDER BY s.create_time DESC", args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	items := []Order{}
	for rows.Next() {
		var x Order
		if e = rows.Scan(&x.ID, &x.Code, &x.StockInType, &x.WarehouseID, &x.WarehouseName, &x.SupplierID, &x.SupplierName, &x.TotalAmount, &x.TotalQuantity, &x.Status, &x.CheckerName, &x.CheckTime, &x.StockerName, &x.StockTime, &x.CreateTime, &x.Remark); e != nil {
			return nil, e
		}
		x.StockInTypeDisplay = typeDisplay(x.StockInType)
		x.StatusDisplay = statusDisplay(x.Status)
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Order, error) {
	var x Order
	e := s.db.QueryRowContext(ctx, listQuery+" WHERE s.id=?", id).Scan(&x.ID, &x.Code, &x.StockInType, &x.WarehouseID, &x.WarehouseName, &x.SupplierID, &x.SupplierName, &x.TotalAmount, &x.TotalQuantity, &x.Status, &x.CheckerName, &x.CheckTime, &x.StockerName, &x.StockTime, &x.CreateTime, &x.Remark)
	if e != nil {
		return x, e
	}
	x.StockInTypeDisplay = typeDisplay(x.StockInType)
	x.StatusDisplay = statusDisplay(x.Status)
	rows, e := s.db.QueryContext(ctx, "SELECT d.id,d.item_id,i.code,i.name,COALESCE(d.location_id,0),COALESCE(l.name,''),d.batch_number,d.quantity,d.unit_cost,d.amount FROM inventory_stock_in_item d JOIN inventory_item i ON i.id=d.item_id LEFT JOIN inventory_warehouse_location l ON l.id=d.location_id WHERE d.stock_in_id=?", id)
	if e != nil {
		return x, e
	}
	defer rows.Close()
	for rows.Next() {
		var line Line
		if e = rows.Scan(&line.ID, &line.ItemID, &line.ItemCode, &line.ItemName, &line.LocationID, &line.LocationName, &line.BatchNumber, &line.Quantity, &line.UnitCost, &line.Amount); e != nil {
			return x, e
		}
		x.Items = append(x.Items, line)
	}
	return x, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return 0, e
	}
	defer tx.Rollback()
	id, e := saveOrder(ctx, tx, 0, input)
	if e == nil {
		e = tx.Commit()
	}
	return id, e
}
func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	_, e = saveOrder(ctx, tx, id, input)
	if e == nil {
		e = tx.Commit()
	}
	return e
}
func saveOrder(ctx context.Context, tx *sql.Tx, id int64, input Input) (int64, error) {
	totalQ, totalA := 0.0, 0.0
	for _, line := range input.Items {
		totalQ += line.Quantity
		totalA += line.Amount
	}
	if id == 0 {
		r, e := tx.ExecContext(ctx, "INSERT INTO inventory_stock_in(code,stock_in_type,warehouse_id,supplier_id,purchase_order_id,production_plan_id,total_amount,total_quantity,status,remark)VALUES(?,?,?,?,?,?,?,?,1,?)", input.Code, input.StockInType, input.WarehouseID, nilID(input.SupplierID), nilID(input.PurchaseOrderID), nilID(input.ProductionPlanID), totalA, totalQ, input.Remark)
		if e != nil {
			return 0, e
		}
		id, _ = r.LastInsertId()
	} else {
		r, e := tx.ExecContext(ctx, "UPDATE inventory_stock_in SET code=?,stock_in_type=?,warehouse_id=?,supplier_id=?,purchase_order_id=?,production_plan_id=?,total_amount=?,total_quantity=?,remark=? WHERE id=? AND status=1", input.Code, input.StockInType, input.WarehouseID, nilID(input.SupplierID), nilID(input.PurchaseOrderID), nilID(input.ProductionPlanID), totalA, totalQ, input.Remark, id)
		if e != nil {
			return id, e
		}
		n, _ := r.RowsAffected()
		if n == 0 {
			return id, ErrInvalidStatus
		}
		if _, e = tx.ExecContext(ctx, "DELETE FROM inventory_stock_in_item WHERE stock_in_id=?", id); e != nil {
			return id, e
		}
	}
	for _, line := range input.Items {
		if _, e := tx.ExecContext(ctx, "INSERT INTO inventory_stock_in_item(stock_in_id,item_id,location_id,batch_number,quantity,unit_cost,amount)VALUES(?,?,?,?,?,?,?)", id, line.ItemID, nilID(line.LocationID), line.BatchNumber, line.Quantity, line.UnitCost, line.Amount); e != nil {
			return id, e
		}
	}
	return id, nil
}
func (s MySQLStore) Check(ctx context.Context, id, actor int64) error {
	r, e := s.db.ExecContext(ctx, "UPDATE inventory_stock_in SET status=2,checker_id=?,check_time=? WHERE id=? AND status=1", nilID(actor), time.Now(), id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func (s MySQLStore) Stock(ctx context.Context, id, actor int64) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	var code string
	var warehouse int64
	var status int
	if e = tx.QueryRowContext(ctx, "SELECT code,warehouse_id,status FROM inventory_stock_in WHERE id=? FOR UPDATE", id).Scan(&code, &warehouse, &status); e != nil {
		return e
	}
	if status != 2 {
		return ErrInvalidStatus
	}
	rows, e := tx.QueryContext(ctx, "SELECT item_id,location_id,batch_number,quantity,unit_cost,amount FROM inventory_stock_in_item WHERE stock_in_id=?", id)
	if e != nil {
		return e
	}
	defer rows.Close()
	for rows.Next() {
		var item, loc sql.NullInt64
		var batch string
		var qty, cost, amount float64
		if e = rows.Scan(&item, &loc, &batch, &qty, &cost, &amount); e != nil {
			return e
		}
		var inventoryID int64
		var before, locked float64
		e = tx.QueryRowContext(ctx, "SELECT id,quantity,locked_quantity FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND location_id <=> ? AND batch_number=? FOR UPDATE", item.Int64, warehouse, nilID(loc.Int64), batch).Scan(&inventoryID, &before, &locked)
		if e == sql.ErrNoRows {
			r, x := tx.ExecContext(ctx, "INSERT INTO inventory_inventory(item_id,warehouse_id,location_id,batch_number,quantity,locked_quantity,available_quantity,unit_cost,total_cost,last_movement_date)VALUES(?,?,?,?,?,?,?,?,?,?)", item.Int64, warehouse, nilID(loc.Int64), batch, qty, 0, qty, cost, amount, time.Now())
			if x != nil {
				return x
			}
			inventoryID, _ = r.LastInsertId()
			before = 0
		} else if e != nil {
			return e
		} else {
			after := before + qty
			if _, e = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,unit_cost=?,total_cost=?,last_movement_date=? WHERE id=?", after, after-locked, cost, after*cost, time.Now(), inventoryID); e != nil {
				return e
			}
		}
		after := before + qty
		if _, e = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('stock_in',?,?,?,?,?,?,?,?,?,'StockIn',?,?,?, '')", code, item.Int64, warehouse, nilID(loc.Int64), batch, qty, cost, amount, before, after, id, code, nilID(actor)); e != nil {
			return e
		}
	}
	if e = rows.Err(); e != nil {
		return e
	}
	r, e := tx.ExecContext(ctx, "UPDATE inventory_stock_in SET status=3,stocker_id=?,stock_time=? WHERE id=? AND status=2", nilID(actor), time.Now(), id)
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
var _ = fmt.Sprintf
