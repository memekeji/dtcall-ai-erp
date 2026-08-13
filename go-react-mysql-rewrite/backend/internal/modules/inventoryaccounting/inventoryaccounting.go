package inventoryaccounting

import "context"

type Account struct {
	ID   int64  `json:"id"`
	Code string `json:"code"`
	Name string `json:"name"`
}

type Profile struct {
	ID                        int64 `json:"id"`
	InventoryAccountID        int64 `json:"inventory_account_id"`
	PurchaseClearingAccountID int64 `json:"purchase_clearing_account_id"`
	CostOfSalesAccountID      int64 `json:"cost_of_sales_account_id"`
	CostVarianceAccountID     int64 `json:"cost_variance_account_id"`
	IsActive                  bool  `json:"is_active"`
}

type Input struct {
	InventoryAccountID        int64 `json:"inventory_account_id"`
	PurchaseClearingAccountID int64 `json:"purchase_clearing_account_id"`
	CostOfSalesAccountID      int64 `json:"cost_of_sales_account_id"`
	CostVarianceAccountID     int64 `json:"cost_variance_account_id"`
	IsActive                  bool  `json:"is_active"`
}

func (v Input) Complete() bool {
	return v.InventoryAccountID > 0 && v.PurchaseClearingAccountID > 0 && v.CostOfSalesAccountID > 0 && v.CostVarianceAccountID > 0
}

type Store interface {
	Get(context.Context) (Profile, []Account, error)
	Save(context.Context, Input) error
}
