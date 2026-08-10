package productionbom

import "context"

type Item struct {
	ID            int64   `json:"id"`
	MaterialName  string  `json:"material_name"`
	MaterialCode  string  `json:"material_code"`
	Specification string  `json:"specification"`
	Unit          string  `json:"unit"`
	Quantity      float64 `json:"quantity"`
	UnitCost      float64 `json:"unit_cost"`
	Supplier      string  `json:"supplier"`
	Remark        string  `json:"remark"`
}
type BOM struct {
	ID          int64  `json:"id"`
	Name        string `json:"name"`
	Code        string `json:"code"`
	ProductID   int64  `json:"product_id"`
	Version     string `json:"version"`
	Description string `json:"description"`
	Status      int    `json:"status"`
	Items       []Item `json:"items"`
}
type Input = BOM
type Store interface {
	List(context.Context) ([]BOM, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
	Copy(context.Context, int64) (int64, error)
}
