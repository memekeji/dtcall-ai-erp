package inventorysales

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

var ErrInvalidStatus = errors.New("invalid sales status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Order, error) {
	q := "SELECT o.id,o.code,c.name,o.status FROM inventory_sales_order o JOIN mimu_customer c ON c.id=o.customer_id"
	args := []any{}
	if f.Status > 0 {
		q += " WHERE o.status=?"
		args = append(args, f.Status)
	}
	rows, e := s.db.QueryContext(ctx, q+" ORDER BY o.create_time DESC", args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Order{}
	for rows.Next() {
		var x Order
		if e = rows.Scan(&x.ID, &x.Code, &x.CustomerName, &x.Status); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Order, error) {
	var x Order
	e := s.db.QueryRowContext(ctx, "SELECT o.id,o.code,c.name,o.status FROM inventory_sales_order o JOIN mimu_customer c ON c.id=o.customer_id WHERE o.id=?", id).Scan(&x.ID, &x.Code, &x.CustomerName, &x.Status)
	if e != nil {
		return x, e
	}
	rows, e := s.db.QueryContext(ctx, "SELECT item_id,quantity,unit_price,amount FROM inventory_sales_order_item WHERE sales_order_id=?", id)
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
	code := "SO" + time.Now().Format("20060102150405.000")
	r, e := tx.ExecContext(ctx, "INSERT INTO inventory_sales_order(code,order_type,customer_id,warehouse_id,total_amount,total_quantity,shipped_amount,shipped_quantity,order_date,status)VALUES(?,?,?,?,?,?,0,0,CURDATE(),1)", code, "standard", v.CustomerID, v.WarehouseID, a, q)
	if e != nil {
		return 0, e
	}
	id, _ := r.LastInsertId()
	for _, l := range v.Items {
		if _, e = tx.ExecContext(ctx, "INSERT INTO inventory_sales_order_item(sales_order_id,item_id,quantity,unit_price,amount,shipped_quantity)VALUES(?,?,?,?,?,0)", id, l.ItemID, l.Quantity, l.UnitPrice, l.Amount); e != nil {
			return 0, e
		}
	}
	return id, tx.Commit()
}
func (s MySQLStore) Review(ctx context.Context, id, actor int64) error {
	r, e := s.db.ExecContext(ctx, "UPDATE inventory_sales_order SET status=2,checker_id=?,check_time=? WHERE id=? AND status=1", nilID(actor), time.Now(), id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func (s MySQLStore) Ship(ctx context.Context, id, actor int64) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	var code string
	var customer, warehouse int64
	var status int
	if e = tx.QueryRowContext(ctx, "SELECT code,customer_id,warehouse_id,status FROM inventory_sales_order WHERE id=? FOR UPDATE", id).Scan(&code, &customer, &warehouse, &status); e != nil {
		return e
	}
	if status != 2 {
		return ErrInvalidStatus
	}
	outCode := "OUT-" + code
	r, e := tx.ExecContext(ctx, "INSERT INTO inventory_stock_out(code,stock_out_type,warehouse_id,customer_id,sales_order_id,total_amount,total_quantity,status,remark) SELECT ?, 'sale',warehouse_id,customer_id,id,total_amount,total_quantity,1,'销售发货生成' FROM inventory_sales_order WHERE id=?", outCode, id)
	if e != nil {
		return e
	}
	outID, _ := r.LastInsertId()
	rows, e := tx.QueryContext(ctx, "SELECT item_id,quantity,unit_price,amount FROM inventory_sales_order_item WHERE sales_order_id=?", id)
	if e != nil {
		return e
	}
	defer rows.Close()
	for rows.Next() {
		var item int64
		var q, p, a float64
		if e = rows.Scan(&item, &q, &p, &a); e != nil {
			return e
		}
		if _, e = tx.ExecContext(ctx, "INSERT INTO inventory_stock_out_item(stock_out_id,item_id,batch_number,quantity,unit_cost,amount,remark)VALUES(?,?, '',?,?,?,'销售发货')", outID, item, q, p, a); e != nil {
			return e
		}
	}
	if e = rows.Err(); e != nil {
		return e
	}
	_, e = tx.ExecContext(ctx, "UPDATE inventory_sales_order SET status=4,shipped_amount=total_amount,shipped_quantity=total_quantity,actual_date=CURDATE() WHERE id=?", id)
	if e != nil {
		return e
	}
	_ = customer
	_ = warehouse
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
