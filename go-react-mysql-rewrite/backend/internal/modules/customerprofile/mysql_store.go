package customerprofile

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Customer, int, error) {
	where, args := " WHERE c.delete_time=0 AND c.belong_uid=?", []any{userID}
	if filter.Search != "" {
		where += " AND (c.name LIKE ? OR c.address LIKE ? OR c.content LIKE ?)"
		term := "%" + filter.Search + "%"
		args = append(args, term, term, term)
	}
	if filter.SourceID > 0 {
		where += " AND c.source_id=?"
		args = append(args, filter.SourceID)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer c"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, customerSelect+where+" ORDER BY c.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Customer{}
	for rows.Next() {
		var item Customer
		if err := rows.Scan(&item.ID, &item.Name, &item.SourceID, &item.SourceName, &item.GradeID, &item.GradeName, &item.IndustryID, &item.ServicesID, &item.IntentName, &item.Province, &item.City, &item.District, &item.Town, &item.Address, &item.Content, &item.Market, &item.Remark, &item.TaxBank, &item.TaxBankSN, &item.TaxNum, &item.TaxMobile, &item.TaxAddress, &item.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Customer, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO mimu_customer (name,source_id,grade_id,industry_id,services_id,province,city,district,town,address,admin_id,belong_uid,content,market,remark,tax_bank,tax_banksn,tax_num,tax_mobile,tax_address,create_time,update_time,delete_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6),0)", input.Name, nullableID(input.SourceID), input.GradeID, input.IndustryID, input.ServicesID, input.Province, input.City, input.District, input.Town, input.Address, userID, userID, input.Content, input.Market, input.Remark, input.TaxBank, input.TaxBankSN, input.TaxNum, input.TaxMobile, input.TaxAddress)
	if err != nil {
		return Customer{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Customer{}, err
	}
	return Customer{ID: id, Name: input.Name}, nil
}
func (s MySQLStore) Update(ctx context.Context, userID, id int64, input Input) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_customer SET name=?,source_id=?,grade_id=?,industry_id=?,services_id=?,province=?,city=?,district=?,town=?,address=?,content=?,market=?,remark=?,tax_bank=?,tax_banksn=?,tax_num=?,tax_mobile=?,tax_address=?,update_time=NOW(6) WHERE id=? AND belong_uid=? AND delete_time=0", input.Name, nullableID(input.SourceID), input.GradeID, input.IndustryID, input.ServicesID, input.Province, input.City, input.District, input.Town, input.Address, input.Content, input.Market, input.Remark, input.TaxBank, input.TaxBankSN, input.TaxNum, input.TaxMobile, input.TaxAddress, id, userID)
	return affected(result, err)
}
func (s MySQLStore) MoveToPublic(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_customer SET belong_uid=0,belong_did=0,share_ids='',update_time=NOW(6) WHERE id=? AND belong_uid=? AND delete_time=0", id, userID)
	return affected(result, err)
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func affected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

const customerSelect = "SELECT c.id,c.name,COALESCE(c.source_id,0),COALESCE(s.title,''),c.grade_id,COALESCE(g.title,''),c.industry_id,c.services_id,COALESCE(i.name,''),c.province,c.city,c.district,c.town,c.address,c.content,c.market,c.remark,c.tax_bank,c.tax_banksn,c.tax_num,c.tax_mobile,c.tax_address,DATE_FORMAT(c.create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer c LEFT JOIN mimu_customer_source s ON s.id=c.source_id LEFT JOIN mimu_customer_grade g ON g.id=c.grade_id LEFT JOIN mimu_customer_intent i ON i.id=c.services_id"

var _ Store = MySQLStore{}
