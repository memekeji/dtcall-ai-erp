package inventorytransfer

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

var ErrInvalidStatus = errors.New("invalid transfer status")
var ErrInsufficientStock = errors.New("insufficient available stock")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, filter ListFilter) ([]Order, error) {
	q := "SELECT t.id,t.code,fw.name,tw.name,t.status FROM inventory_stock_transfer t JOIN inventory_warehouse fw ON fw.id=t.from_warehouse_id JOIN inventory_warehouse tw ON tw.id=t.to_warehouse_id"
	args := []any{}
	if filter.Status > 0 {
		q += " WHERE t.status=?"
		args = append(args, filter.Status)
	}
	rows, err := s.db.QueryContext(ctx, q+" ORDER BY t.create_time DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Order{}
	for rows.Next() {
		var x Order
		if err = rows.Scan(&x.ID, &x.Code, &x.FromWarehouseName, &x.ToWarehouseName, &x.Status); err != nil {
			return nil, err
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Order, error) {
	var x Order
	err := s.db.QueryRowContext(ctx, "SELECT t.id,t.code,fw.name,tw.name,t.status FROM inventory_stock_transfer t JOIN inventory_warehouse fw ON fw.id=t.from_warehouse_id JOIN inventory_warehouse tw ON tw.id=t.to_warehouse_id WHERE t.id=?", id).Scan(&x.ID, &x.Code, &x.FromWarehouseName, &x.ToWarehouseName, &x.Status)
	if err != nil {
		return x, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT item_id,from_location_id,to_location_id,batch_number,quantity,unit_cost,amount FROM inventory_stock_transfer_item WHERE stock_transfer_id=?", id)
	if err != nil {
		return x, err
	}
	defer rows.Close()
	for rows.Next() {
		var l Line
		if err = rows.Scan(&l.ItemID, &l.FromLocationID, &l.ToLocationID, &l.BatchNumber, &l.Quantity, &l.UnitCost, &l.Amount); err != nil {
			return x, err
		}
		x.Items = append(x.Items, l)
	}
	return x, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	qty, amount := 0.0, 0.0
	for _, l := range input.Items {
		qty += l.Quantity
		amount += l.Amount
	}
	r, err := tx.ExecContext(ctx, "INSERT INTO inventory_stock_transfer(code,from_warehouse_id,to_warehouse_id,total_quantity,total_amount,status,remark)VALUES(?,?,?,?,?,1,?)", input.Code, input.FromWarehouseID, input.ToWarehouseID, qty, amount, input.Remark)
	if err != nil {
		return 0, err
	}
	id, _ := r.LastInsertId()
	for _, l := range input.Items {
		if _, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transfer_item(stock_transfer_id,item_id,from_location_id,to_location_id,batch_number,quantity,unit_cost,amount)VALUES(?,?,?,?,?,?,?,?)", id, l.ItemID, nilID(l.FromLocationID), nilID(l.ToLocationID), l.BatchNumber, l.Quantity, l.UnitCost, l.Amount); err != nil {
			return 0, err
		}
	}
	return id, tx.Commit()
}
func (s MySQLStore) Check(ctx context.Context, id, actor int64) error {
	r, err := s.db.ExecContext(ctx, "UPDATE inventory_stock_transfer SET status=2,checker_id=?,check_time=? WHERE id=? AND status=1", nilID(actor), time.Now(), id)
	if err != nil {
		return err
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func (s MySQLStore) Execute(ctx context.Context, id, actor int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var code string
	var from, to int64
	var status int
	if err = tx.QueryRowContext(ctx, "SELECT code,from_warehouse_id,to_warehouse_id,status FROM inventory_stock_transfer WHERE id=? FOR UPDATE", id).Scan(&code, &from, &to, &status); err != nil {
		return err
	}
	if status != 2 {
		return ErrInvalidStatus
	}
	rows, err := tx.QueryContext(ctx, "SELECT item_id,from_location_id,to_location_id,batch_number,quantity,unit_cost,amount FROM inventory_stock_transfer_item WHERE stock_transfer_id=?", id)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var item, fromLoc, toLoc sql.NullInt64
		var batch string
		var qty, cost, amount float64
		if err = rows.Scan(&item, &fromLoc, &toLoc, &batch, &qty, &cost, &amount); err != nil {
			return err
		}
		var sourceID int64
		var before, locked float64
		err = tx.QueryRowContext(ctx, "SELECT id,quantity,locked_quantity FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND location_id <=> ? AND batch_number=? FOR UPDATE", item.Int64, from, nilID(fromLoc.Int64), batch).Scan(&sourceID, &before, &locked)
		if err == sql.ErrNoRows || before-locked < qty {
			return ErrInsufficientStock
		}
		if err != nil {
			return err
		}
		after := before - qty
		if _, err = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,total_cost=?,last_movement_date=? WHERE id=?", after, after-locked, after*cost, time.Now(), sourceID); err != nil {
			return err
		}
		if _, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('transfer',?,?,?,?,?,?,?,?,?,'StockTransfer',?,?,?,'调出')", code, item.Int64, from, nilID(fromLoc.Int64), batch, qty, cost, amount, before, after, id, code, nilID(actor)); err != nil {
			return err
		}
		var targetID int64
		var targetBefore, targetLocked float64
		err = tx.QueryRowContext(ctx, "SELECT id,quantity,locked_quantity FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND location_id <=> ? AND batch_number=? FOR UPDATE", item.Int64, to, nilID(toLoc.Int64), batch).Scan(&targetID, &targetBefore, &targetLocked)
		if err == sql.ErrNoRows {
			r, e := tx.ExecContext(ctx, "INSERT INTO inventory_inventory(item_id,warehouse_id,location_id,batch_number,quantity,locked_quantity,available_quantity,unit_cost,total_cost,last_movement_date)VALUES(?,?,?,?,?,?,?,?,?,?)", item.Int64, to, nilID(toLoc.Int64), batch, qty, 0, qty, cost, amount, time.Now())
			if e != nil {
				return e
			}
			targetID, _ = r.LastInsertId()
			targetBefore = 0
		} else if err != nil {
			return err
		} else {
			targetAfter := targetBefore + qty
			if _, err = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,unit_cost=?,total_cost=?,last_movement_date=? WHERE id=?", targetAfter, targetAfter-targetLocked, cost, targetAfter*cost, time.Now(), targetID); err != nil {
				return err
			}
		}
		targetAfter := targetBefore + qty
		if _, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('transfer',?,?,?,?,?,?,?,?,?,'StockTransfer',?,?,?,'调入')", code, item.Int64, to, nilID(toLoc.Int64), batch, qty, cost, amount, targetBefore, targetAfter, id, code, nilID(actor)); err != nil {
			return err
		}
	}
	if err = rows.Err(); err != nil {
		return err
	}
	r, err := tx.ExecContext(ctx, "UPDATE inventory_stock_transfer SET status=4,executor_id=?,execute_time=?,complete_time=? WHERE id=? AND status=2", nilID(actor), time.Now(), time.Now(), id)
	if err != nil {
		return err
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrInvalidStatus
	}
	return tx.Commit()
}
func (s MySQLStore) Cancel(ctx context.Context, id, _ int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE inventory_stock_transfer SET status=5 WHERE id=? AND status IN (1,2)", id)
	if err != nil {
		return err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
