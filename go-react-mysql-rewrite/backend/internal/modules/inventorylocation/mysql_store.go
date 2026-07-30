package inventorylocation

import (
	"context"
	"database/sql"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

const locationSelect = "SELECT l.id,l.warehouse_id,COALESCE(l.parent_id,0),COALESCE(w.name,''),COALESCE(p.name,''),l.name,l.code,l.location_type,l.capacity,l.status,l.sort,'' FROM inventory_warehouse_location l LEFT JOIN inventory_warehouse w ON w.id=l.warehouse_id LEFT JOIN inventory_warehouse_location p ON p.id=l.parent_id"

func (s MySQLStore) List(ctx context.Context, warehouseID int64) ([]Location, error) {
	query, args := locationSelect, []any{}
	if warehouseID > 0 {
		query += " WHERE l.warehouse_id=?"
		args = append(args, warehouseID)
	}
	rows, err := s.db.QueryContext(ctx, query+" ORDER BY l.warehouse_id,l.sort,l.code", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Location{}
	for rows.Next() {
		item, err := scanLocation(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Location, error) {
	item, err := scanLocation(s.db.QueryRowContext(ctx, locationSelect+" WHERE l.id=?", id))
	if errors.Is(err, sql.ErrNoRows) {
		return Location{}, ErrNotFound
	}
	return item, err
}
func (s MySQLStore) Create(ctx context.Context, input Input) (Location, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO inventory_warehouse_location (warehouse_id,parent_id,name,code,location_type,capacity,status,sort,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.WarehouseID, nullableID(input.ParentID), input.Name, input.Code, input.LocationType, input.Capacity, input.Status, input.Sort)
	if err != nil {
		return Location{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Location{}, err
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	result, err := s.db.ExecContext(ctx, "UPDATE inventory_warehouse_location SET warehouse_id=?,parent_id=?,name=?,code=?,location_type=?,capacity=?,status=?,sort=?,update_time=NOW(6) WHERE id=?", input.WarehouseID, nullableID(input.ParentID), input.Name, input.Code, input.LocationType, input.Capacity, input.Status, input.Sort, id)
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
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	if exists(s.db.QueryRowContext(ctx, "SELECT id FROM inventory_warehouse_location WHERE parent_id=? LIMIT 1", id)) {
		return ErrHasChildren
	}
	if exists(s.db.QueryRowContext(ctx, "SELECT id FROM inventory WHERE location_id=? LIMIT 1", id)) {
		return ErrHasInventory
	}
	result, err := s.db.ExecContext(ctx, "DELETE FROM inventory_warehouse_location WHERE id=?", id)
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
func exists(row *sql.Row) bool { var id int64; return row.Scan(&id) == nil }

type locationScanner interface{ Scan(...any) error }

func scanLocation(row locationScanner) (Location, error) {
	var item Location
	err := row.Scan(&item.ID, &item.WarehouseID, &item.ParentID, &item.WarehouseName, &item.ParentName, &item.Name, &item.Code, &item.LocationType, &item.Capacity, &item.Status, &item.Sort, &item.FullPath)
	return item, err
}

var _ Store = MySQLStore{}
