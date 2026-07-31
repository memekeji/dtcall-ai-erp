package productionequipment

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context) ([]Equipment, error) {
	rows, e := s.db.QueryContext(c, "SELECT id,name,code,model,manufacturer,location,status,COALESCE(responsible_person_id,0),maintenance_cycle,description FROM production_equipment ORDER BY id DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Equipment{}
	for rows.Next() {
		var x Equipment
		if e := rows.Scan(&x.ID, &x.Name, &x.Code, &x.Model, &x.Manufacturer, &x.Location, &x.Status, &x.ResponsiblePersonID, &x.MaintenanceCycle, &x.Description); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Create(c context.Context, v Input) (int64, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO production_equipment(name,code,model,manufacturer,location,status,responsible_person_id,maintenance_cycle,description,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", v.Name, v.Code, v.Model, v.Manufacturer, v.Location, v.Status, nilID(v.ResponsiblePersonID), v.MaintenanceCycle, v.Description)
	if e != nil {
		return 0, e
	}
	return r.LastInsertId()
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	r, e := s.db.ExecContext(c, "UPDATE production_equipment SET name=?,code=?,model=?,manufacturer=?,location=?,status=?,responsible_person_id=?,maintenance_cycle=?,description=?,update_time=NOW(6) WHERE id=?", v.Name, v.Code, v.Model, v.Manufacturer, v.Location, v.Status, nilID(v.ResponsiblePersonID), v.MaintenanceCycle, v.Description, id)
	return affected(r, e)
}
func (s MySQLStore) Delete(c context.Context, id int64) error {
	r, e := s.db.ExecContext(c, "DELETE FROM production_equipment WHERE id=?", id)
	return affected(r, e)
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}
func affected(r sql.Result, e error) error {
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil || n == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
