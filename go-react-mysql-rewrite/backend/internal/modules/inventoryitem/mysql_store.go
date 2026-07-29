package inventoryitem

import (
	"context"
	"database/sql"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }

const q = "SELECT i.id,i.name,i.code,COALESCE(i.category_id,0),COALESCE(c.name,''),i.specification,i.unit,i.weight,i.length,i.width,i.height,i.volume,i.qr_code,i.standard_cost,i.average_cost,i.latest_cost,i.retail_price,i.wholesale_price,i.min_stock,i.max_stock,i.reorder_point,i.safety_stock,i.shelf_life,i.barcode,i.image,i.description,i.status FROM inventory_item i LEFT JOIN inventory_category c ON c.id=i.category_id"

func (s MySQLStore) List(c context.Context) ([]Item, error) {
	r, e := s.db.QueryContext(c, q+" ORDER BY i.code")
	if e != nil {
		return nil, e
	}
	defer r.Close()
	v := []Item{}
	for r.Next() {
		var x Item
		if e = scanItem(r, &x); e != nil {
			return nil, e
		}
		v = append(v, x)
	}
	return v, r.Err()
}
func (s MySQLStore) Get(c context.Context, id int64) (Item, error) {
	var x Item
	e := scanItem(s.db.QueryRowContext(c, q+" WHERE i.id=?", id), &x)
	if errors.Is(e, sql.ErrNoRows) {
		e = ErrNotFound
	}
	return x, e
}
func (s MySQLStore) Create(c context.Context, v Input) (Item, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO inventory_item(name,code,category_id,specification,unit,weight,length,width,height,volume,qr_code,standard_cost,average_cost,latest_cost,retail_price,wholesale_price,min_stock,max_stock,reorder_point,safety_stock,shelf_life,barcode,image,description,status)VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", v.Name, v.Code, nilID(v.CategoryID), v.Specification, v.Unit, v.Weight, v.Length, v.Width, v.Height, v.Volume, v.QRCode, v.StandardCost, v.AverageCost, v.LatestCost, v.RetailPrice, v.WholesalePrice, v.MinStock, v.MaxStock, v.ReorderPoint, v.SafetyStock, v.ShelfLife, v.Barcode, v.Image, v.Description, v.Status)
	if e != nil {
		return Item{}, e
	}
	id, _ := r.LastInsertId()
	return s.Get(c, id)
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	r, e := s.db.ExecContext(c, "UPDATE inventory_item SET name=?,code=?,category_id=?,specification=?,unit=?,weight=?,length=?,width=?,height=?,volume=?,qr_code=?,standard_cost=?,average_cost=?,latest_cost=?,retail_price=?,wholesale_price=?,min_stock=?,max_stock=?,reorder_point=?,safety_stock=?,shelf_life=?,barcode=?,image=?,description=?,status=? WHERE id=?", v.Name, v.Code, nilID(v.CategoryID), v.Specification, v.Unit, v.Weight, v.Length, v.Width, v.Height, v.Volume, v.QRCode, v.StandardCost, v.AverageCost, v.LatestCost, v.RetailPrice, v.WholesalePrice, v.MinStock, v.MaxStock, v.ReorderPoint, v.SafetyStock, v.ShelfLife, v.Barcode, v.Image, v.Description, v.Status, id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func (s MySQLStore) Delete(c context.Context, id int64) error {
	_, e := s.db.ExecContext(c, "DELETE FROM inventory_item WHERE id=?", id)
	return e
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}

type scanner interface{ Scan(...any) error }

func scanItem(row scanner, item *Item) error {
	return row.Scan(&item.ID, &item.Name, &item.Code, &item.CategoryID, &item.CategoryName, &item.Specification, &item.Unit, &item.Weight, &item.Length, &item.Width, &item.Height, &item.Volume, &item.QRCode, &item.StandardCost, &item.AverageCost, &item.LatestCost, &item.RetailPrice, &item.WholesalePrice, &item.MinStock, &item.MaxStock, &item.ReorderPoint, &item.SafetyStock, &item.ShelfLife, &item.Barcode, &item.Image, &item.Description, &item.Status)
}
