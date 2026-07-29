package inventoryitem

import (
	"context"
	"database/sql"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }

const q = "SELECT i.id,i.name,i.code,COALESCE(i.category_id,0),COALESCE(c.name,''),i.unit,i.standard_cost,i.status FROM inventory_item i LEFT JOIN inventory_category c ON c.id=i.category_id"

func (s MySQLStore) List(c context.Context) ([]Item, error) {
	r, e := s.db.QueryContext(c, q+" ORDER BY i.code")
	if e != nil {
		return nil, e
	}
	defer r.Close()
	v := []Item{}
	for r.Next() {
		var x Item
		if e = r.Scan(&x.ID, &x.Name, &x.Code, &x.CategoryID, &x.CategoryName, &x.Unit, &x.StandardCost, &x.Status); e != nil {
			return nil, e
		}
		v = append(v, x)
	}
	return v, r.Err()
}
func (s MySQLStore) Get(c context.Context, id int64) (Item, error) {
	var x Item
	e := s.db.QueryRowContext(c, q+" WHERE i.id=?", id).Scan(&x.ID, &x.Name, &x.Code, &x.CategoryID, &x.CategoryName, &x.Unit, &x.StandardCost, &x.Status)
	if errors.Is(e, sql.ErrNoRows) {
		e = ErrNotFound
	}
	return x, e
}
func (s MySQLStore) Create(c context.Context, v Input) (Item, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO inventory_item(name,code,category_id,unit,standard_cost,status)VALUES(?,?,?,?,?,?)", v.Name, v.Code, nilID(v.CategoryID), v.Unit, v.StandardCost, v.Status)
	if e != nil {
		return Item{}, e
	}
	id, _ := r.LastInsertId()
	return s.Get(c, id)
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	r, e := s.db.ExecContext(c, "UPDATE inventory_item SET name=?,code=?,category_id=?,unit=?,standard_cost=?,status=? WHERE id=?", v.Name, v.Code, nilID(v.CategoryID), v.Unit, v.StandardCost, v.Status, id)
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
