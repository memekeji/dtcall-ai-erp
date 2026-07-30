package inventoryalert

import (
	"context"
	"database/sql"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Alert, error) {
	q := "SELECT a.id,i.code,i.name,w.name,a.alert_type,a.current_quantity,a.threshold_value,a.message,a.status FROM inventory_alert a JOIN inventory_item i ON i.id=a.item_id JOIN inventory_warehouse w ON w.id=a.warehouse_id"
	clauses, args := []string{}, []any{}
	if f.AlertType != "" {
		clauses = append(clauses, "a.alert_type=?")
		args = append(args, f.AlertType)
	}
	if f.Status > 0 {
		clauses = append(clauses, "a.status=?")
		args = append(args, f.Status)
	}
	if len(clauses) > 0 {
		q += " WHERE " + strings.Join(clauses, " AND ")
	}
	rows, e := s.db.QueryContext(ctx, q+" ORDER BY a.create_time DESC", args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Alert{}
	for rows.Next() {
		var x Alert
		if e = rows.Scan(&x.ID, &x.ItemCode, &x.ItemName, &x.WarehouseName, &x.AlertType, &x.CurrentQuantity, &x.ThresholdValue, &x.Message, &x.Status); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Handle(ctx context.Context, id int64, status int, actor int64) error {
	_, e := s.db.ExecContext(ctx, "UPDATE inventory_alert SET status=?,handler_id=?,handle_time=? WHERE id=? AND status=1", status, nilID(actor), time.Now(), id)
	return e
}
func (s MySQLStore) Scan(ctx context.Context) (int, error) {
	result, err := s.db.ExecContext(ctx, `INSERT INTO inventory_alert(item_id,warehouse_id,alert_type,current_quantity,threshold_value,message,status) SELECT v.item_id,v.warehouse_id,CASE WHEN v.quantity<=i.min_stock THEN 'low_stock' ELSE 'reorder' END,v.quantity,CASE WHEN v.quantity<=i.min_stock THEN i.min_stock ELSE i.reorder_point END,CONCAT(i.name,' 库存低于预警阈值'),1 FROM inventory_inventory v JOIN inventory_item i ON i.id=v.item_id WHERE (i.min_stock>0 AND v.available_quantity<=i.min_stock) OR (i.reorder_point>0 AND v.available_quantity<=i.reorder_point) AND NOT EXISTS (SELECT 1 FROM inventory_alert a WHERE a.item_id=v.item_id AND a.warehouse_id=v.warehouse_id AND a.status=1 AND a.alert_type IN ('low_stock','reorder'))`)
	if err != nil {
		return 0, err
	}
	n, _ := result.RowsAffected()
	return int(n), nil
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
