package inventoryaccounting

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) Get(ctx context.Context) (Profile, []Account, error) {
	profile := Profile{}
	err := s.db.QueryRowContext(ctx, `SELECT id,COALESCE(inventory_account_id,0),COALESCE(purchase_clearing_account_id,0),COALESCE(cost_of_sales_account_id,0),COALESCE(cost_variance_account_id,0),is_active FROM inventory_accounting_profile ORDER BY id LIMIT 1`).Scan(&profile.ID, &profile.InventoryAccountID, &profile.PurchaseClearingAccountID, &profile.CostOfSalesAccountID, &profile.CostVarianceAccountID, &profile.IsActive)
	if err != nil && err != sql.ErrNoRows {
		return Profile{}, nil, err
	}
	rows, err := s.db.QueryContext(ctx, `SELECT id,code,name FROM finance_chart_of_account WHERE status='active' ORDER BY code`)
	if err != nil {
		return Profile{}, nil, err
	}
	defer rows.Close()
	accounts := []Account{}
	for rows.Next() {
		var account Account
		if err := rows.Scan(&account.ID, &account.Code, &account.Name); err != nil {
			return Profile{}, nil, err
		}
		accounts = append(accounts, account)
	}
	return profile, accounts, rows.Err()
}

func (s MySQLStore) Save(ctx context.Context, input Input) error {
	var count int
	if err := s.db.QueryRowContext(ctx, `SELECT COUNT(*) FROM finance_chart_of_account WHERE status='active' AND id IN (?,?,?,?)`, input.InventoryAccountID, input.PurchaseClearingAccountID, input.CostOfSalesAccountID, input.CostVarianceAccountID).Scan(&count); err != nil {
		return err
	}
	if count != 4 {
		return sql.ErrNoRows
	}
	result, err := s.db.ExecContext(ctx, `UPDATE inventory_accounting_profile SET inventory_account_id=?,purchase_clearing_account_id=?,cost_of_sales_account_id=?,cost_variance_account_id=?,is_active=? ORDER BY id LIMIT 1`, input.InventoryAccountID, input.PurchaseClearingAccountID, input.CostOfSalesAccountID, input.CostVarianceAccountID, input.IsActive)
	if err != nil {
		return err
	}
	changed, err := result.RowsAffected()
	if err != nil || changed > 0 {
		return err
	}
	_, err = s.db.ExecContext(ctx, `INSERT INTO inventory_accounting_profile(inventory_account_id,purchase_clearing_account_id,cost_of_sales_account_id,cost_variance_account_id,is_active) VALUES(?,?,?,?,?)`, input.InventoryAccountID, input.PurchaseClearingAccountID, input.CostOfSalesAccountID, input.CostVarianceAccountID, input.IsActive)
	return err
}

var _ Store = MySQLStore{}
