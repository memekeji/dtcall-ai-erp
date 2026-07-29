package inventorywarehouse

import (
	"context"
	"database/sql"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

const warehouseSelect = "SELECT w.id,w.name,w.code,w.warehouse_type,w.address,COALESCE(w.manager_id,0),COALESCE(a.name,''),w.phone,w.email,w.capacity,w.used_capacity,w.status,w.is_default,w.remark,DATE_FORMAT(w.create_time,'%Y-%m-%d %H:%i:%s') FROM inventory_warehouse w LEFT JOIN mimu_admin a ON a.id=w.manager_id"

func (s MySQLStore) List(ctx context.Context) ([]Warehouse, error) {
	rows, err := s.db.QueryContext(ctx, warehouseSelect+" ORDER BY w.code")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Warehouse{}
	for rows.Next() {
		item, err := scanWarehouse(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Warehouse, error) {
	item, err := scanWarehouse(s.db.QueryRowContext(ctx, warehouseSelect+" WHERE w.id=?", id))
	if errors.Is(err, sql.ErrNoRows) {
		return Warehouse{}, ErrNotFound
	}
	return item, err
}
func (s MySQLStore) Create(ctx context.Context, input Input) (Warehouse, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Warehouse{}, err
	}
	defer tx.Rollback()
	if input.IsDefault {
		if _, err = tx.ExecContext(ctx, "UPDATE inventory_warehouse SET is_default=0 WHERE is_default=1"); err != nil {
			return Warehouse{}, err
		}
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO inventory_warehouse (name,code,warehouse_type,address,manager_id,phone,email,capacity,used_capacity,status,is_default,remark,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.WarehouseType, input.Address, nullableID(input.ManagerID), input.Phone, input.Email, input.Capacity, 0, input.Status, input.IsDefault, input.Remark)
	if err != nil {
		return Warehouse{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Warehouse{}, err
	}
	if err = tx.Commit(); err != nil {
		return Warehouse{}, err
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if input.IsDefault {
		if _, err = tx.ExecContext(ctx, "UPDATE inventory_warehouse SET is_default=0 WHERE id<>? AND is_default=1", id); err != nil {
			return err
		}
	}
	result, err := tx.ExecContext(ctx, "UPDATE inventory_warehouse SET name=?,code=?,warehouse_type=?,address=?,manager_id=?,phone=?,email=?,capacity=?,status=?,is_default=?,remark=?,update_time=NOW(6) WHERE id=?", input.Name, input.Code, input.WarehouseType, input.Address, nullableID(input.ManagerID), input.Phone, input.Email, input.Capacity, input.Status, input.IsDefault, input.Remark, id)
	if err != nil {
		return err
	}
	changed, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if changed == 0 {
		return ErrNotFound
	}
	return tx.Commit()
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	var inventoryID int64
	if err := s.db.QueryRowContext(ctx, "SELECT id FROM inventory WHERE warehouse_id=? LIMIT 1", id).Scan(&inventoryID); err == nil {
		return ErrHasInventory
	} else if !errors.Is(err, sql.ErrNoRows) {
		return err
	}
	result, err := s.db.ExecContext(ctx, "DELETE FROM inventory_warehouse WHERE id=?", id)
	if err != nil {
		return err
	}
	changed, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if changed == 0 {
		return ErrNotFound
	}
	return nil
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}

type warehouseScanner interface{ Scan(...any) error }

func scanWarehouse(scanner warehouseScanner) (Warehouse, error) {
	var item Warehouse
	err := scanner.Scan(&item.ID, &item.Name, &item.Code, &item.WarehouseType, &item.Address, &item.ManagerID, &item.ManagerName, &item.Phone, &item.Email, &item.Capacity, &item.UsedCapacity, &item.Status, &item.IsDefault, &item.Remark, &item.CreateTime)
	return item, err
}

var _ Store = MySQLStore{}
