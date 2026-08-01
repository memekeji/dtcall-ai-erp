package crminteraction

import (
	"context"
	"database/sql"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListContacts(ctx context.Context, userID, customerID int64) ([]Contact, error) {
	query := "SELECT co.id,co.customer_id,co.contact_person,co.phone,co.is_primary,co.position,co.email,DATE_FORMAT(co.create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_contact co JOIN mimu_customer c ON c.id=co.customer_id WHERE c.belong_uid=? AND c.delete_time=0"
	args := []any{userID}
	if customerID > 0 {
		query += " AND co.customer_id=?"
		args = append(args, customerID)
	}
	query += " ORDER BY co.is_primary DESC,co.id DESC"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Contact{}
	for rows.Next() {
		var item Contact
		if err := rows.Scan(&item.ID, &item.CustomerID, &item.ContactPerson, &item.Phone, &item.IsPrimary, &item.Position, &item.Email, &item.CreateTime); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveContact(ctx context.Context, userID, id int64, input ContactInput) (Contact, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Contact{}, err
	}
	defer tx.Rollback()
	if err = ownsCustomer(ctx, tx, userID, input.CustomerID); err != nil {
		return Contact{}, err
	}
	if id > 0 {
		var oldCustomerID int64
		err = tx.QueryRowContext(ctx, "SELECT co.customer_id FROM mimu_customer_contact co JOIN mimu_customer c ON c.id=co.customer_id WHERE co.id=? AND c.belong_uid=? AND c.delete_time=0", id, userID).Scan(&oldCustomerID)
		if err != nil {
			return Contact{}, err
		}
		if input.IsPrimary {
			if _, err = tx.ExecContext(ctx, "UPDATE mimu_customer_contact SET is_primary=0 WHERE customer_id=?", input.CustomerID); err != nil {
				return Contact{}, err
			}
		}
		result, err := tx.ExecContext(ctx, "UPDATE mimu_customer_contact SET customer_id=?,contact_person=?,phone=?,is_primary=?,position=?,email=?,update_time=NOW(6) WHERE id=?", input.CustomerID, input.ContactPerson, input.Phone, input.IsPrimary, input.Position, nullString(input.Email), id)
		if err != nil {
			return Contact{}, err
		}
		if err = affected(result, nil); err != nil {
			return Contact{}, err
		}
	} else {
		if input.IsPrimary {
			if _, err = tx.ExecContext(ctx, "UPDATE mimu_customer_contact SET is_primary=0 WHERE customer_id=?", input.CustomerID); err != nil {
				return Contact{}, err
			}
		}
		result, err := tx.ExecContext(ctx, "INSERT INTO mimu_customer_contact(customer_id,contact_person,phone,is_primary,position,email,create_time,update_time) VALUES(?,?,?,?,?,?,NOW(6),NOW(6))", input.CustomerID, input.ContactPerson, input.Phone, input.IsPrimary, nullString(input.Position), nullString(input.Email))
		if err != nil {
			return Contact{}, err
		}
		id, err = result.LastInsertId()
		if err != nil {
			return Contact{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return Contact{}, err
	}
	return Contact{ID: id, CustomerID: input.CustomerID, ContactPerson: input.ContactPerson, Phone: input.Phone, IsPrimary: input.IsPrimary, Position: input.Position, Email: input.Email}, nil
}
func (s MySQLStore) DeleteContact(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE co FROM mimu_customer_contact co JOIN mimu_customer c ON c.id=co.customer_id WHERE co.id=? AND c.belong_uid=? AND c.delete_time=0", id, userID)
	return affected(result, err)
}

func (s MySQLStore) ListFollowRecords(ctx context.Context, userID, customerID int64) ([]FollowRecord, error) {
	query := "SELECT f.id,f.customer_id,f.follow_user_id,c.name,f.follow_type,f.content,'',DATE_FORMAT(f.follow_time,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(f.next_follow_time,'%Y-%m-%d %H:%i:%s'),''),DATE_FORMAT(f.create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_follow_record f JOIN mimu_customer c ON c.id=f.customer_id WHERE c.belong_uid=? AND c.delete_time=0 AND f.delete_time=0"
	args := []any{userID}
	if customerID > 0 {
		query += " AND f.customer_id=?"
		args = append(args, customerID)
	}
	query += " ORDER BY f.follow_time DESC,f.id DESC"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []FollowRecord{}
	for rows.Next() {
		var item FollowRecord
		if err := rows.Scan(&item.ID, &item.CustomerID, &item.FollowUserID, &item.CustomerName, &item.FollowType, &item.Content, &item.FollowUserName, &item.FollowTime, &item.NextFollowTime, &item.CreateTime); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveFollowRecord(ctx context.Context, userID, id int64, input FollowInput) (FollowRecord, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return FollowRecord{}, err
	}
	defer tx.Rollback()
	if err = ownsCustomer(ctx, tx, userID, input.CustomerID); err != nil {
		return FollowRecord{}, err
	}
	next := nullableTime(input.NextFollowTime)
	if id > 0 {
		result, err := tx.ExecContext(ctx, "UPDATE mimu_customer_follow_record f JOIN mimu_customer c ON c.id=f.customer_id SET f.customer_id=?,f.follow_type=?,f.content=?,f.next_follow_time=?,f.update_time=NOW(6) WHERE f.id=? AND c.belong_uid=? AND c.delete_time=0 AND f.delete_time=0", input.CustomerID, input.FollowType, input.Content, next, id, userID)
		if err = affected(result, err); err != nil {
			return FollowRecord{}, err
		}
	} else {
		result, err := tx.ExecContext(ctx, "INSERT INTO mimu_customer_follow_record(customer_id,follow_type,content,follow_user_id,follow_time,next_follow_time,create_time,update_time,delete_time) VALUES(?,?,?,?,NOW(6),?,NOW(6),NOW(6),0)", input.CustomerID, input.FollowType, input.Content, input.FollowUserID, next)
		if err != nil {
			return FollowRecord{}, err
		}
		id, err = result.LastInsertId()
		if err != nil {
			return FollowRecord{}, err
		}
	}
	_, err = tx.ExecContext(ctx, "UPDATE mimu_customer SET follow_time=UNIX_TIMESTAMP(NOW()),next_time=COALESCE(UNIX_TIMESTAMP(?),0),update_time=NOW(6) WHERE id=? AND belong_uid=? AND delete_time=0", next, input.CustomerID, userID)
	if err != nil {
		return FollowRecord{}, err
	}
	if err = tx.Commit(); err != nil {
		return FollowRecord{}, err
	}
	return FollowRecord{ID: id, CustomerID: input.CustomerID, FollowUserID: input.FollowUserID, FollowType: input.FollowType, Content: input.Content}, nil
}
func (s MySQLStore) DeleteFollowRecord(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_customer_follow_record f JOIN mimu_customer c ON c.id=f.customer_id SET f.delete_time=UNIX_TIMESTAMP(NOW()),f.update_time=NOW(6) WHERE f.id=? AND c.belong_uid=? AND c.delete_time=0 AND f.delete_time=0", id, userID)
	return affected(result, err)
}

func (s MySQLStore) ListCallRecords(ctx context.Context, userID, customerID int64) ([]CallRecord, error) {
	query := "SELECT r.id,COALESCE(r.customer_id,0),COALESCE(c.name,r.customer_name,''),r.phone,DATE_FORMAT(r.call_time,'%Y-%m-%d %H:%i:%s'),r.duration,r.status,r.call_count,COALESCE(r.flow_id,''),COALESCE(r.remark,''),DATE_FORMAT(r.update_time,'%Y-%m-%d %H:%i:%s') FROM mimu_customer_call_record r LEFT JOIN mimu_customer c ON c.id=r.customer_id WHERE r.create_user_id=? AND (r.customer_id IS NULL OR (c.belong_uid=? AND c.delete_time=0))"
	args := []any{userID, userID}
	if customerID > 0 {
		query += " AND r.customer_id=?"
		args = append(args, customerID)
	}
	query += " ORDER BY r.call_time DESC,r.id DESC"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []CallRecord{}
	for rows.Next() {
		var item CallRecord
		if err := rows.Scan(&item.ID, &item.CustomerID, &item.CustomerName, &item.Phone, &item.CallTime, &item.Duration, &item.Status, &item.CallCount, &item.FlowID, &item.Remark, &item.UpdateTime); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveCallRecord(ctx context.Context, userID, id int64, input CallInput) (CallRecord, error) {
	if input.CustomerID > 0 {
		if err := ownsCustomerDB(ctx, s.db, userID, input.CustomerID); err != nil {
			return CallRecord{}, err
		}
	}
	if id > 0 {
		result, err := s.db.ExecContext(ctx, "UPDATE mimu_customer_call_record SET customer_id=?,customer_name=?,phone=?,duration=?,status=?,call_count=?,flow_id=?,remark=?,update_time=NOW(6) WHERE id=? AND create_user_id=?", nullableID(input.CustomerID), nullString(input.CustomerName), input.Phone, input.Duration, input.Status, input.CallCount, nullString(input.FlowID), nullString(input.Remark), id, userID)
		if err = affected(result, err); err != nil {
			return CallRecord{}, err
		}
	} else {
		result, err := s.db.ExecContext(ctx, "INSERT INTO mimu_customer_call_record(customer_id,customer_name,phone,call_time,duration,status,call_count,flow_id,remark,create_user_id,update_time) VALUES(?,?,?,NOW(6),?,?,?,?,?,?,NOW(6))", nullableID(input.CustomerID), nullString(input.CustomerName), input.Phone, input.Duration, input.Status, input.CallCount, nullString(input.FlowID), nullString(input.Remark), userID)
		if err != nil {
			return CallRecord{}, err
		}
		id, err = result.LastInsertId()
		if err != nil {
			return CallRecord{}, err
		}
	}
	return CallRecord{ID: id, CustomerID: input.CustomerID, CustomerName: input.CustomerName, Phone: input.Phone, Duration: input.Duration, Status: input.Status, CallCount: input.CallCount, FlowID: input.FlowID, Remark: input.Remark}, nil
}
func (s MySQLStore) UpdateCallStatus(ctx context.Context, userID, id int64, status, duration int) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_customer_call_record SET status=?,duration=?,update_time=NOW(6) WHERE id=? AND create_user_id=?", status, duration, id, userID)
	return affected(result, err)
}
func (s MySQLStore) DeleteCallRecord(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM mimu_customer_call_record WHERE id=? AND create_user_id=?", id, userID)
	return affected(result, err)
}

type queryer interface {
	QueryRowContext(context.Context, string, ...any) *sql.Row
}

func ownsCustomer(ctx context.Context, q queryer, userID, customerID int64) error {
	return ownsCustomerDB(ctx, q, userID, customerID)
}
func ownsCustomerDB(ctx context.Context, q queryer, userID, customerID int64) error {
	var id int64
	err := q.QueryRowContext(ctx, "SELECT id FROM mimu_customer WHERE id=? AND belong_uid=? AND delete_time=0", customerID, userID).Scan(&id)
	return err
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func nullString(value string) any {
	if value == "" {
		return nil
	}
	return value
}
func nullableTime(value *time.Time) any {
	if value == nil {
		return nil
	}
	return *value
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

var _ Store = MySQLStore{}
