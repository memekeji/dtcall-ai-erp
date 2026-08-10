package productionbom

import (
	"context"
	"database/sql"
	"strconv"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context) ([]BOM, error) {
	rows, e := s.db.QueryContext(c, "SELECT id,name,code,COALESCE(product_id,0),version,description,status FROM production_bom ORDER BY id DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	v := []BOM{}
	for rows.Next() {
		var x BOM
		if e = rows.Scan(&x.ID, &x.Name, &x.Code, &x.ProductID, &x.Version, &x.Description, &x.Status); e != nil {
			return nil, e
		}
		x.Items, e = s.items(c, x.ID)
		if e != nil {
			return nil, e
		}
		v = append(v, x)
	}
	return v, rows.Err()
}
func (s MySQLStore) items(c context.Context, id int64) ([]Item, error) {
	r, e := s.db.QueryContext(c, "SELECT id,material_name,material_code,specification,unit,quantity,unit_cost,supplier,remark FROM production_bom_item WHERE bom_id=? ORDER BY id", id)
	if e != nil {
		return nil, e
	}
	defer r.Close()
	v := []Item{}
	for r.Next() {
		var x Item
		if e = r.Scan(&x.ID, &x.MaterialName, &x.MaterialCode, &x.Specification, &x.Unit, &x.Quantity, &x.UnitCost, &x.Supplier, &x.Remark); e != nil {
			return nil, e
		}
		v = append(v, x)
	}
	return v, r.Err()
}
func (s MySQLStore) Create(c context.Context, v Input) (int64, error) {
	tx, e := s.db.BeginTx(c, nil)
	if e != nil {
		return 0, e
	}
	r, e := tx.ExecContext(c, "INSERT INTO production_bom(name,code,product_id,version,description,status,create_time,update_time)VALUES(?,?,?,?,?,?,NOW(6),NOW(6))", v.Name, v.Code, nilID(v.ProductID), v.Version, v.Description, v.Status)
	if e != nil {
		tx.Rollback()
		return 0, e
	}
	id, e := r.LastInsertId()
	if e == nil {
		e = s.replace(c, tx, id, v.Items)
	}
	if e != nil {
		tx.Rollback()
		return 0, e
	}
	return id, tx.Commit()
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	tx, e := s.db.BeginTx(c, nil)
	if e != nil {
		return e
	}
	r, e := tx.ExecContext(c, "UPDATE production_bom SET name=?,code=?,product_id=?,version=?,description=?,status=?,update_time=NOW(6) WHERE id=?", v.Name, v.Code, nilID(v.ProductID), v.Version, v.Description, v.Status, id)
	if e == nil {
		n, _ := r.RowsAffected()
		if n == 0 {
			e = sql.ErrNoRows
		}
	}
	if e == nil {
		e = s.replace(c, tx, id, v.Items)
	}
	if e != nil {
		tx.Rollback()
		return e
	}
	return tx.Commit()
}
func (s MySQLStore) replace(c context.Context, tx *sql.Tx, id int64, v []Item) error {
	if _, e := tx.ExecContext(c, "DELETE FROM production_bom_item WHERE bom_id=?", id); e != nil {
		return e
	}
	for _, x := range v {
		if _, e := tx.ExecContext(c, "INSERT INTO production_bom_item(bom_id,material_name,material_code,specification,unit,quantity,unit_cost,total_cost,supplier,remark)VALUES(?,?,?,?,?,?,?,?,?,?)", id, x.MaterialName, x.MaterialCode, x.Specification, x.Unit, x.Quantity, x.UnitCost, x.Quantity*x.UnitCost, x.Supplier, x.Remark); e != nil {
			return e
		}
	}
	return nil
}
func (s MySQLStore) Delete(c context.Context, id int64) error {
	r, e := s.db.ExecContext(c, "DELETE FROM production_bom WHERE id=?", id)
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil || n == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func (s MySQLStore) Copy(c context.Context, id int64) (int64, error) {
	tx, err := s.db.BeginTx(c, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	var code string
	if err = tx.QueryRowContext(c, "SELECT code FROM production_bom WHERE id=? FOR UPDATE", id).Scan(&code); err != nil {
		return 0, err
	}
	copyCode := code + "-COPY"
	for suffix := 2; ; suffix++ {
		var exists bool
		if err = tx.QueryRowContext(c, "SELECT EXISTS(SELECT 1 FROM production_bom WHERE code=?)", copyCode).Scan(&exists); err != nil {
			return 0, err
		}
		if !exists {
			break
		}
		copyCode = code + "-COPY-" + strconv.Itoa(suffix)
	}
	result, err := tx.ExecContext(c, "INSERT INTO production_bom(name,code,product_id,version,description,status,create_time,update_time) SELECT CONCAT(name,'-副本'),?,product_id,version,description,1,NOW(6),NOW(6) FROM production_bom WHERE id=?", copyCode, id)
	if err != nil {
		return 0, err
	}
	newID, err := result.LastInsertId()
	if err != nil {
		return 0, err
	}
	if _, err = tx.ExecContext(c, "INSERT INTO production_bom_item(bom_id,material_name,material_code,specification,unit,quantity,unit_cost,total_cost,supplier,remark) SELECT ?,material_name,material_code,specification,unit,quantity,unit_cost,total_cost,supplier,remark FROM production_bom_item WHERE bom_id=?", newID, id); err != nil {
		return 0, err
	}
	return newID, tx.Commit()
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}

var _ Store = MySQLStore{}
