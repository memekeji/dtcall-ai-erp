package enterprise

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context) ([]Enterprise, error) {
	rows, err := s.db.QueryContext(ctx, enterpriseSelect+" WHERE status=1 ORDER BY create_time DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Enterprise{}
	for rows.Next() {
		item, err := scanEnterprise(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) Get(ctx context.Context, id int64) (Enterprise, error) {
	item, err := scanEnterprise(s.db.QueryRowContext(ctx, enterpriseSelect+" WHERE id=? LIMIT 1", id))
	if errors.Is(err, sql.ErrNoRows) {
		return Enterprise{}, ErrNotFound
	}
	return item, err
}

func (s MySQLStore) Create(ctx context.Context, input EnterpriseInput) (Enterprise, error) {
	now := time.Now().Unix()
	result, err := s.db.ExecContext(ctx, "INSERT INTO mimu_enterprise (title,city,bank,bank_sn,tax_num,phone,address,remark,status,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,?,?)", input.Title, input.City, input.Bank, input.BankNumber, input.TaxNumber, input.Phone, input.Address, input.Remark, input.Status, now, now)
	if err != nil {
		return Enterprise{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Enterprise{}, err
	}
	return s.Get(ctx, id)
}

func (s MySQLStore) Update(ctx context.Context, id int64, input EnterpriseInput) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_enterprise SET title=?,city=?,bank=?,bank_sn=?,tax_num=?,phone=?,address=?,remark=?,status=?,update_time=? WHERE id=?", input.Title, input.City, input.Bank, input.BankNumber, input.TaxNumber, input.Phone, input.Address, input.Remark, input.Status, time.Now().Unix(), id)
	if err != nil {
		return err
	}
	if changed, _ := result.RowsAffected(); changed == 0 {
		return ErrNotFound
	}
	return nil
}

const enterpriseSelect = "SELECT id,title,city,bank,bank_sn,tax_num,phone,address,remark,status,create_time,update_time FROM mimu_enterprise"

type enterpriseScanner interface{ Scan(...any) error }

func scanEnterprise(scanner enterpriseScanner) (Enterprise, error) {
	var item Enterprise
	err := scanner.Scan(&item.ID, &item.Title, &item.City, &item.Bank, &item.BankNumber, &item.TaxNumber, &item.Phone, &item.Address, &item.Remark, &item.Status, &item.CreatedAt, &item.UpdatedAt)
	return item, err
}

var _ Store = MySQLStore{}
