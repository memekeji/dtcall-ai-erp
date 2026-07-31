package inventorypurchase

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

var ErrInvalidStatus = errors.New("invalid purchase status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Order, error) {
	q := "SELECT p.id,p.code,sp.name,p.status FROM inventory_purchase_order p JOIN basedata_supplier sp ON sp.id=p.supplier_id"
	args := []any{}
	if f.Status > 0 {
		q += " WHERE p.status=?"
		args = append(args, f.Status)
	}
	rows, e := s.db.QueryContext(ctx, q+" ORDER BY p.create_time DESC", args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Order{}
	for rows.Next() {
		var x Order
		if e = rows.Scan(&x.ID, &x.Code, &x.SupplierName, &x.Status); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Order, error) {
	var x Order
	e := s.db.QueryRowContext(ctx, "SELECT p.id,p.code,sp.name,p.status FROM inventory_purchase_order p JOIN basedata_supplier sp ON sp.id=p.supplier_id WHERE p.id=?", id).Scan(&x.ID, &x.Code, &x.SupplierName, &x.Status)
	if e != nil {
		return x, e
	}
	rows, e := s.db.QueryContext(ctx, "SELECT item_id,quantity,unit_price,amount FROM inventory_purchase_order_item WHERE purchase_order_id=?", id)
	if e != nil {
		return x, e
	}
	defer rows.Close()
	for rows.Next() {
		var l Line
		if e = rows.Scan(&l.ItemID, &l.Quantity, &l.UnitPrice, &l.Amount); e != nil {
			return x, e
		}
		x.Items = append(x.Items, l)
	}
	return x, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, v Input) (int64, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return 0, e
	}
	defer tx.Rollback()
	q, a := 0.0, 0.0
	for _, l := range v.Items {
		q += l.Quantity
		a += l.Amount
	}
	code := "PO" + time.Now().Format("20060102150405.000")
	r, e := tx.ExecContext(ctx, "INSERT INTO inventory_purchase_order(code,order_type,supplier_id,warehouse_id,total_amount,total_quantity,received_amount,received_quantity,order_date,status)VALUES(?,?,?,?,?,?,0,0,CURDATE(),1)", code, "standard", v.SupplierID, v.WarehouseID, a, q)
	if e != nil {
		return 0, e
	}
	id, _ := r.LastInsertId()
	for _, l := range v.Items {
		if _, e = tx.ExecContext(ctx, "INSERT INTO inventory_purchase_order_item(purchase_order_id,item_id,quantity,unit_price,amount,received_quantity,unit_cost)VALUES(?,?,?,?,?,0,0)", id, l.ItemID, l.Quantity, l.UnitPrice, l.Amount); e != nil {
			return 0, e
		}
	}
	return id, tx.Commit()
}
func (s MySQLStore) Review(ctx context.Context, id, actor int64) error {
	r, e := s.db.ExecContext(ctx, "UPDATE inventory_purchase_order SET status=2,checker_id=?,check_time=? WHERE id=? AND status=1", nilID(actor), time.Now(), id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func (s MySQLStore) Receive(ctx context.Context, id, actor int64) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	var code string
	var supplier, warehouse int64
	var status int
	if e = tx.QueryRowContext(ctx, "SELECT code,supplier_id,warehouse_id,status FROM inventory_purchase_order WHERE id=? FOR UPDATE", id).Scan(&code, &supplier, &warehouse, &status); e != nil {
		return e
	}
	if status != 2 && status != 3 {
		return ErrInvalidStatus
	}
	stockCode := "IN-" + code
	r, e := tx.ExecContext(ctx, "INSERT INTO inventory_stock_in(code,stock_in_type,warehouse_id,supplier_id,purchase_order_id,total_amount,total_quantity,status,remark) SELECT ?, 'purchase', warehouse_id,supplier_id,id,total_amount,total_quantity,1,'采购收货生成' FROM inventory_purchase_order WHERE id=?", stockCode, id)
	if e != nil {
		return e
	}
	stockID, _ := r.LastInsertId()
	rows, e := tx.QueryContext(ctx, "SELECT item_id,quantity,unit_price,amount FROM inventory_purchase_order_item WHERE purchase_order_id=?", id)
	if e != nil {
		return e
	}
	defer rows.Close()
	for rows.Next() {
		var item int64
		var q, c, a float64
		if e = rows.Scan(&item, &q, &c, &a); e != nil {
			return e
		}
		if _, e = tx.ExecContext(ctx, "INSERT INTO inventory_stock_in_item(stock_in_id,item_id,batch_number,quantity,unit_cost,amount,remark)VALUES(?,?, '',?,?,?,'采购收货')", stockID, item, q, c, a); e != nil {
			return e
		}
	}
	if e = rows.Err(); e != nil {
		return e
	}
	_, e = tx.ExecContext(ctx, "UPDATE inventory_purchase_order SET status=4,received_amount=total_amount,received_quantity=total_quantity,actual_date=CURDATE() WHERE id=?", id)
	if e != nil {
		return e
	}
	_ = actor
	return tx.Commit()
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
