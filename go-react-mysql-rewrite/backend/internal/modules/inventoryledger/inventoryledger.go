package inventoryledger

import "context"

type Balance struct {
	ID                int64   `json:"id"`
	ItemID            int64   `json:"item_id"`
	ItemCode          string  `json:"item_code"`
	ItemName          string  `json:"item_name"`
	ItemUnit          string  `json:"item_unit"`
	CategoryName      string  `json:"category_name"`
	WarehouseID       int64   `json:"warehouse_id"`
	WarehouseName     string  `json:"warehouse_name"`
	LocationID        int64   `json:"location_id"`
	LocationName      string  `json:"location_name"`
	BatchNumber       string  `json:"batch_number"`
	Quantity          float64 `json:"quantity"`
	LockedQuantity    float64 `json:"locked_quantity"`
	AvailableQuantity float64 `json:"available_quantity"`
	UnitCost          float64 `json:"unit_cost"`
	TotalCost         float64 `json:"total_cost"`
	Status            string  `json:"status"`
	StatusDisplay     string  `json:"status_display"`
	ExpiryDate        string  `json:"expiry_date"`
}

type BalanceSummary struct {
	TotalQuantity float64 `json:"total_quantity"`
	TotalValue    float64 `json:"total_value"`
}
type SummaryRow struct {
	Name     string  `json:"name"`
	Quantity float64 `json:"quantity"`
	Value    float64 `json:"value"`
}
type ReportSummary struct {
	TotalItems    int          `json:"total_items"`
	TotalQuantity float64      `json:"total_quantity"`
	TotalValue    float64      `json:"total_value"`
	ByCategory    []SummaryRow `json:"by_category"`
	ByWarehouse   []SummaryRow `json:"by_warehouse"`
}
type TransactionReport struct {
	TotalIn      float64       `json:"total_in"`
	TotalOut     float64       `json:"total_out"`
	Transactions []Transaction `json:"transactions"`
}

// ValuationReport is the batch-level inventory valuation returned by the
// legacy /inventory/api/report/valuation/ endpoint.
type ValuationReport struct {
	TotalValue float64          `json:"total_value"`
	Batches    []ValuationBatch `json:"batches"`
}

type ValuationBatch struct {
	InventoryID       int64   `json:"inventory_id"`
	ItemCode          string  `json:"item_code"`
	ItemName          string  `json:"item_name"`
	WarehouseName     string  `json:"warehouse_name"`
	LocationName      string  `json:"location_name"`
	BatchNumber       string  `json:"batch_number"`
	Quantity          float64 `json:"quantity"`
	LockedQuantity    float64 `json:"locked_quantity"`
	AvailableQuantity float64 `json:"available_quantity"`
	UnitCost          float64 `json:"unit_cost"`
	TotalCost         float64 `json:"total_cost"`
	ExpiryDate        string  `json:"expiry_date"`
}

type Transaction struct {
	ID                     int64   `json:"id"`
	TransactionType        string  `json:"transaction_type"`
	TransactionTypeDisplay string  `json:"transaction_type_display"`
	TransactionCode        string  `json:"transaction_code"`
	ItemCode               string  `json:"item_code"`
	ItemName               string  `json:"item_name"`
	WarehouseName          string  `json:"warehouse_name"`
	LocationName           string  `json:"location_name"`
	BatchNumber            string  `json:"batch_number"`
	Quantity               float64 `json:"quantity"`
	UnitCost               float64 `json:"unit_cost"`
	BeforeQuantity         float64 `json:"before_quantity"`
	AfterQuantity          float64 `json:"after_quantity"`
	ReferenceType          string  `json:"reference_type"`
	ReferenceCode          string  `json:"reference_code"`
	OperatorName           string  `json:"operator_name"`
	CreateTime             string  `json:"create_time"`
}

type BalanceFilter struct {
	ItemID, WarehouseID, LocationID, CategoryID int64
	ItemCode, ItemName, Status                  string
}

type TransactionFilter struct {
	Type, ItemCode, StartDate, EndDate string
}

type Store interface {
	ListBalances(context.Context, BalanceFilter) ([]Balance, BalanceSummary, error)
	ListTransactions(context.Context, TransactionFilter) ([]Transaction, error)
	ReportSummary(context.Context, BalanceFilter) (ReportSummary, error)
	ReportTransactions(context.Context, TransactionFilter) (TransactionReport, error)
	ReportValuation(context.Context, int64) (ValuationReport, error)
}

func balanceStatusDisplay(status string) string {
	return map[string]string{"normal": "正常", "locked": "锁定", "quarantine": "隔离"}[status]
}

func transactionTypeDisplay(kind string) string {
	return map[string]string{"stock_in": "入库", "stock_out": "出库", "transfer": "调拨", "adjustment": "调整", "check": "盘点", "lock": "锁定", "unlock": "解锁", "return": "退货", "scrap": "报废"}[kind]
}
