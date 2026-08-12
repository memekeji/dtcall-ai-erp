package inventorystockout

import (
	"context"
	"database/sql"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

const listQuery = "SELECT s.id,s.code,s.stock_out_type,s.warehouse_id,w.name,COALESCE(s.customer_id,0),COALESCE(cu.name,''),s.total_amount,s.total_quantity,s.status,COALESCE(c.name,''),COALESCE(DATE_FORMAT(s.check_time,'%Y-%m-%d %H:%i:%s'),''),COALESCE(k.name,''),COALESCE(DATE_FORMAT(s.stock_time,'%Y-%m-%d %H:%i:%s'),''),DATE_FORMAT(s.create_time,'%Y-%m-%d %H:%i:%s'),s.remark FROM inventory_stock_out s JOIN inventory_warehouse w ON w.id=s.warehouse_id LEFT JOIN mimu_customer cu ON cu.id=s.customer_id LEFT JOIN mimu_admin c ON c.id=s.checker_id LEFT JOIN mimu_admin k ON k.id=s.stocker_id"

func (s MySQLStore) List(ctx context.Context, filter ListFilter) ([]Order, error) {
	query, args := listQuery, []any{}
	clauses := []string{}
	if filter.Status > 0 {
		clauses = append(clauses, "s.status=?")
		args = append(args, filter.Status)
	}
	if filter.StockOutType != "" {
		clauses = append(clauses, "s.stock_out_type=?")
		args = append(args, filter.StockOutType)
	}
	if len(clauses) > 0 {
		query += " WHERE " + strings.Join(clauses, " AND ")
	}
	rows, err := s.db.QueryContext(ctx, query+" ORDER BY s.create_time DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	result := []Order{}
	for rows.Next() {
		x, err := scanOrder(rows)
		if err != nil {
			return nil, err
		}
		result = append(result, x)
	}
	return result, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Order, error) {
	row := s.db.QueryRowContext(ctx, listQuery+" WHERE s.id=?", id)
	var x Order
	if _, err := scanOrder(row, &x); err != nil {
		return x, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT d.id,d.item_id,i.code,i.name,COALESCE(d.location_id,0),COALESCE(l.name,''),d.batch_number,d.quantity,d.unit_cost,d.amount FROM inventory_stock_out_item d JOIN inventory_item i ON i.id=d.item_id LEFT JOIN inventory_warehouse_location l ON l.id=d.location_id WHERE d.stock_out_id=?", id)
	if err != nil {
		return x, err
	}
	defer rows.Close()
	for rows.Next() {
		var line Line
		if err = rows.Scan(&line.ID, &line.ItemID, &line.ItemCode, &line.ItemName, &line.LocationID, &line.LocationName, &line.BatchNumber, &line.Quantity, &line.UnitCost, &line.Amount); err != nil {
			return x, err
		}
		x.Items = append(x.Items, line)
	}
	return x, rows.Err()
}

type scanner interface{ Scan(...any) error }

func scanOrder(source scanner, target ...*Order) (Order, error) {
	var x Order
	if len(target) > 0 {
		x = *target[0]
	}
	err := source.Scan(&x.ID, &x.Code, &x.StockOutType, &x.WarehouseID, &x.WarehouseName, &x.CustomerID, &x.CustomerName, &x.TotalAmount, &x.TotalQuantity, &x.Status, &x.CheckerName, &x.CheckTime, &x.StockerName, &x.StockTime, &x.CreateTime, &x.Remark)
	x.StockOutTypeDisplay = typeDisplay(x.StockOutType)
	x.StatusDisplay = statusDisplay(x.Status)
	if len(target) > 0 {
		*target[0] = x
	}
	return x, err
}
func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	id, err := saveOrder(ctx, tx, 0, input)
	if err == nil {
		err = tx.Commit()
	}
	return id, err
}
func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	_, err = saveOrder(ctx, tx, id, input)
	if err == nil {
		err = tx.Commit()
	}
	return err
}
func saveOrder(ctx context.Context, tx *sql.Tx, id int64, input Input) (int64, error) {
	totalQ, totalA := 0.0, 0.0
	for _, line := range input.Items {
		totalQ += line.Quantity
		totalA += line.Amount
	}
	if id == 0 {
		result, err := tx.ExecContext(ctx, "INSERT INTO inventory_stock_out(code,stock_out_type,warehouse_id,customer_id,sales_order_id,production_task_id,total_amount,total_quantity,status,remark)VALUES(?,?,?,?,?,?,?,?,1,?)", input.Code, input.StockOutType, input.WarehouseID, nilID(input.CustomerID), nilID(input.SalesOrderID), nilID(input.ProductionTaskID), totalA, totalQ, input.Remark)
		if err != nil {
			return 0, err
		}
		id, _ = result.LastInsertId()
	} else {
		result, err := tx.ExecContext(ctx, "UPDATE inventory_stock_out SET code=?,stock_out_type=?,warehouse_id=?,customer_id=?,sales_order_id=?,production_task_id=?,total_amount=?,total_quantity=?,remark=? WHERE id=? AND status=1", input.Code, input.StockOutType, input.WarehouseID, nilID(input.CustomerID), nilID(input.SalesOrderID), nilID(input.ProductionTaskID), totalA, totalQ, input.Remark, id)
		if err != nil {
			return id, err
		}
		affected, _ := result.RowsAffected()
		if affected == 0 {
			return id, ErrInvalidStatus
		}
		if _, err = tx.ExecContext(ctx, "DELETE FROM inventory_stock_out_item WHERE stock_out_id=?", id); err != nil {
			return id, err
		}
	}
	for _, line := range input.Items {
		if _, err := tx.ExecContext(ctx, "INSERT INTO inventory_stock_out_item(stock_out_id,item_id,location_id,batch_number,quantity,unit_cost,amount,remark)VALUES(?,?,?,?,?,?,?,'')", id, line.ItemID, nilID(line.LocationID), line.BatchNumber, line.Quantity, line.UnitCost, line.Amount); err != nil {
			return id, err
		}
	}
	return id, nil
}
func (s MySQLStore) Check(ctx context.Context, id, actor int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE inventory_stock_out SET status=2,checker_id=?,check_time=? WHERE id=? AND status=1", nilID(actor), time.Now(), id)
	if err != nil {
		return err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func (s MySQLStore) Stock(ctx context.Context, id, actor int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var code string
	var warehouse int64
	var status int
	if err = tx.QueryRowContext(ctx, "SELECT code,warehouse_id,status FROM inventory_stock_out WHERE id=? FOR UPDATE", id).Scan(&code, &warehouse, &status); err != nil {
		return err
	}
	if status != 2 {
		return ErrInvalidStatus
	}
	rows, err := tx.QueryContext(ctx, "SELECT item_id,location_id,batch_number,quantity,unit_cost,amount FROM inventory_stock_out_item WHERE stock_out_id=?", id)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var item, location sql.NullInt64
		var batch string
		var quantity, cost, amount float64
		if err = rows.Scan(&item, &location, &batch, &quantity, &cost, &amount); err != nil {
			return err
		}
		var inventoryID int64
		var before, locked float64
		err = tx.QueryRowContext(ctx, "SELECT id,quantity,locked_quantity FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND location_id <=> ? AND batch_number=? FOR UPDATE", item.Int64, warehouse, nilID(location.Int64), batch).Scan(&inventoryID, &before, &locked)
		if err == sql.ErrNoRows || before-locked < quantity {
			return ErrInsufficientStock
		}
		if err != nil {
			return err
		}
		after := before - quantity
		if _, err = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,total_cost=?,last_movement_date=? WHERE id=?", after, after-locked, after*cost, time.Now(), inventoryID); err != nil {
			return err
		}
		if _, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('stock_out',?,?,?,?,?,?,?,?,?,'StockOut',?,?,?,'')", code, item.Int64, warehouse, nilID(location.Int64), batch, quantity, cost, amount, before, after, id, code, nilID(actor)); err != nil {
			return err
		}
	}
	if err = rows.Err(); err != nil {
		return err
	}
	result, err := tx.ExecContext(ctx, "UPDATE inventory_stock_out SET status=3,stocker_id=?,stock_time=? WHERE id=? AND status=2", nilID(actor), time.Now(), id)
	if err != nil {
		return err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return ErrInvalidStatus
	}
	return tx.Commit()
}
func (s MySQLStore) Cancel(ctx context.Context, id, _ int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE inventory_stock_out SET status=4 WHERE id=? AND status IN (1,2)", id)
	if err != nil {
		return err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func nilID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}

var _ Store = MySQLStore{}
