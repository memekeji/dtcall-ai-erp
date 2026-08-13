package customerprofile

import (
	"context"
	"database/sql"
	"strconv"
	"strings"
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
func (s MySQLStore) ListPublic(ctx context.Context, filter Filter) ([]Customer, int, error) {
	return s.listByState(ctx, "c.belong_uid=0 AND c.discard_time=0", filter, true)
}
func (s MySQLStore) ListAbandoned(ctx context.Context, filter Filter) ([]Customer, int, error) {
	return s.listByState(ctx, "c.discard_time>0", filter, false)
}
func (s MySQLStore) listByState(ctx context.Context, state string, filter Filter, contacts bool) ([]Customer, int, error) {
	where, args := " WHERE c.delete_time=0 AND "+state, []any{}
	if filter.Search != "" {
		term := "%" + filter.Search + "%"
		where += " AND c.name LIKE ?"
		args = append(args, term)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer c"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	selectSQL := customerSelect
	if contacts {
		selectSQL += ",COALESCE((SELECT cc.contact_person FROM mimu_customer_contact cc WHERE cc.customer_id=c.id ORDER BY cc.is_primary DESC,cc.id LIMIT 1),''),COALESCE((SELECT cc.phone FROM mimu_customer_contact cc WHERE cc.customer_id=c.id ORDER BY cc.is_primary DESC,cc.id LIMIT 1),'')"
	} else {
		selectSQL += ",DATE_FORMAT(FROM_UNIXTIME(c.discard_time),'%Y-%m-%d %H:%i:%s')"
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, selectSQL+where+" ORDER BY c.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Customer{}
	for rows.Next() {
		var item Customer
		if contacts {
			err = rows.Scan(&item.ID, &item.Name, &item.SourceID, &item.SourceName, &item.GradeID, &item.GradeName, &item.IndustryID, &item.ServicesID, &item.IntentName, &item.Province, &item.City, &item.District, &item.Town, &item.Address, &item.Content, &item.Market, &item.Remark, &item.TaxBank, &item.TaxBankSN, &item.TaxNum, &item.TaxMobile, &item.TaxAddress, &item.CreatedAt, &item.ContactName, &item.ContactPhone)
		} else {
			err = rows.Scan(&item.ID, &item.Name, &item.SourceID, &item.SourceName, &item.GradeID, &item.GradeName, &item.IndustryID, &item.ServicesID, &item.IntentName, &item.Province, &item.City, &item.District, &item.Town, &item.Address, &item.Content, &item.Market, &item.Remark, &item.TaxBank, &item.TaxBankSN, &item.TaxNum, &item.TaxMobile, &item.TaxAddress, &item.CreatedAt, &item.DiscardTime)
		}
		if err != nil {
			return nil, 0, err
		}
		item.Grade, item.Source = item.GradeName, item.SourceName
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) SharedEmployees(ctx context.Context, userID, id int64) ([]int64, error) {
	var raw string
	err := s.db.QueryRowContext(ctx, "SELECT share_ids FROM mimu_customer WHERE id=? AND delete_time=0 AND (belong_uid=? OR FIND_IN_SET(?,share_ids)>0)", id, userID, userID).Scan(&raw)
	if err != nil {
		return nil, err
	}
	return parseSharedIDs(raw), nil
}
func (s MySQLStore) SetSharedEmployees(ctx context.Context, userID, id int64, ids []int64) error {
	parts := make([]string, len(ids))
	for index, value := range ids {
		parts[index] = strconv.FormatInt(value, 10)
	}
	return affected(s.db.ExecContext(ctx, "UPDATE mimu_customer SET share_ids=?,update_time=NOW(6) WHERE id=? AND belong_uid=? AND delete_time=0", strings.Join(parts, ","), id, userID))
}
func (s MySQLStore) ClaimPublic(ctx context.Context, userID, id int64) error {
	return affected(s.db.ExecContext(ctx, "UPDATE mimu_customer SET belong_uid=?,belong_did=COALESCE(NULLIF((SELECT did FROM mimu_admin WHERE id=?),0),0),belong_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE id=? AND belong_uid=0 AND discard_time=0 AND delete_time=0", userID, userID, id))
}
func (s MySQLStore) Discard(ctx context.Context, userID, id int64) error {
	return affected(s.db.ExecContext(ctx, "UPDATE mimu_customer SET discard_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE id=? AND discard_time=0 AND delete_time=0 AND (belong_uid=0 OR belong_uid=? OR FIND_IN_SET(?,share_ids)>0)", id, userID, userID))
}
func (s MySQLStore) Restore(ctx context.Context, userID, id int64) error {
	return affected(s.db.ExecContext(ctx, "UPDATE mimu_customer SET discard_time=0,belong_uid=0,belong_did=0,share_ids='',update_time=NOW(6) WHERE id=? AND discard_time>0 AND delete_time=0 AND (belong_uid=? OR FIND_IN_SET(?,share_ids)>0)", id, userID, userID))
}
func (s MySQLStore) CleanAbandoned(ctx context.Context, days int) (int, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_customer SET delete_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE delete_time=0 AND discard_time>0 AND discard_time < UNIX_TIMESTAMP() - ?*86400", days)
	if err != nil {
		return 0, err
	}
	count, err := result.RowsAffected()
	return int(count), err
}
func (s MySQLStore) AutoMoveToPublic(ctx context.Context, days int) (int, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_customer SET belong_uid=0,belong_did=0,share_ids='',distribute_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE delete_time=0 AND discard_time=0 AND belong_uid>0 AND follow_time < UNIX_TIMESTAMP() - ?*86400", days)
	if err != nil {
		return 0, err
	}
	count, err := result.RowsAffected()
	return int(count), err
}
func (s MySQLStore) ImportProgress(ctx context.Context, taskID string) (ImportProgress, error) {
	var item ImportProgress
	err := s.db.QueryRowContext(ctx, "SELECT task_id,status,percent,message,total_rows,success_rows,error_rows,errors FROM customer_import_task WHERE task_id=?", taskID).Scan(&item.TaskID, &item.Status, &item.Percent, &item.Message, &item.Total, &item.Success, &item.Error, &item.Errors)
	return item, err
}
func parseSharedIDs(raw string) []int64 {
	values := []int64{}
	for _, part := range strings.Split(raw, ",") {
		if id, err := strconv.ParseInt(strings.TrimSpace(part), 10, 64); err == nil && id > 0 {
			values = append(values, id)
		}
	}
	return values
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
