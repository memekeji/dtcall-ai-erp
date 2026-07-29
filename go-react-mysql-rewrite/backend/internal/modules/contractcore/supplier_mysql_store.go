package contractcore

import (
	"context"
	"database/sql"
	"errors"
)

var ErrNotFound = errors.New("supplier not found")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context, q string) ([]Supplier, int, error) {
	where, args := " WHERE 1=1", []any{}
	if q != "" {
		where += " AND (name LIKE ? OR code LIKE ? OR contact_person LIKE ?)"
		x := "%" + q + "%"
		args = []any{x, x, x}
	}
	var n int
	if e := s.db.QueryRowContext(c, "SELECT COUNT(*) FROM basedata_supplier"+where, args...).Scan(&n); e != nil {
		return nil, 0, e
	}
	rows, e := s.db.QueryContext(c, "SELECT id,name,code,contact_person,contact_phone,contact_email,address,tax_number,bank_account,bank_name,credit_level,business_scope,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM basedata_supplier"+where+" ORDER BY id DESC", args...)
	if e != nil {
		return nil, 0, e
	}
	defer rows.Close()
	x := []Supplier{}
	for rows.Next() {
		var v Supplier
		if e = rows.Scan(&v.ID, &v.Name, &v.Code, &v.ContactPerson, &v.ContactPhone, &v.ContactEmail, &v.Address, &v.TaxNumber, &v.BankAccount, &v.BankName, &v.CreditLevel, &v.BusinessScope, &v.Active, &v.CreatedAt); e != nil {
			return nil, 0, e
		}
		x = append(x, v)
	}
	return x, n, rows.Err()
}
func (s MySQLStore) Create(c context.Context, v Input) (Supplier, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO basedata_supplier (name,code,contact_person,contact_phone,contact_email,address,tax_number,bank_account,bank_name,credit_level,business_scope,is_active,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NOW(6))", v.Name, v.Code, v.ContactPerson, v.ContactPhone, v.ContactEmail, v.Address, v.TaxNumber, v.BankAccount, v.BankName, v.CreditLevel, v.BusinessScope, v.Active)
	if e != nil {
		return Supplier{}, e
	}
	id, e := r.LastInsertId()
	return Supplier{ID: id, Name: v.Name}, e
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	return affected(s.db.ExecContext(c, "UPDATE basedata_supplier SET name=?,code=?,contact_person=?,contact_phone=?,contact_email=?,address=?,tax_number=?,bank_account=?,bank_name=?,credit_level=?,business_scope=?,is_active=? WHERE id=?", v.Name, v.Code, v.ContactPerson, v.ContactPhone, v.ContactEmail, v.Address, v.TaxNumber, v.BankAccount, v.BankName, v.CreditLevel, v.BusinessScope, v.Active, id))
}
func (s MySQLStore) Delete(c context.Context, id int64) error {
	return affected(s.db.ExecContext(c, "DELETE FROM basedata_supplier WHERE id=?", id))
}
func affected(r sql.Result, e error) error {
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil || n == 0 {
		return ErrNotFound
	}
	return nil
}

var _ Store = MySQLStore{}
