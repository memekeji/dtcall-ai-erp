package inventoryledger

import (
	"context"
	"database/sql"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

const balanceQuery = "SELECT v.id,v.item_id,i.code,i.name,i.unit,COALESCE(c.name,''),v.warehouse_id,w.name,COALESCE(v.location_id,0),COALESCE(l.name,''),v.batch_number,v.quantity,v.locked_quantity,v.available_quantity,v.unit_cost,v.total_cost,v.status,COALESCE(DATE_FORMAT(v.expiry_date,'%Y-%m-%d'),'') FROM inventory_inventory v JOIN inventory_item i ON i.id=v.item_id LEFT JOIN inventory_category c ON c.id=i.category_id JOIN inventory_warehouse w ON w.id=v.warehouse_id LEFT JOIN inventory_warehouse_location l ON l.id=v.location_id"

func (s MySQLStore) ListBalances(ctx context.Context, filter BalanceFilter) ([]Balance, BalanceSummary, error) {
	where, args := balanceWhere(filter)
	rows, err := s.db.QueryContext(ctx, balanceQuery+where+" ORDER BY i.code,w.code,v.batch_number", args...)
	if err != nil {
		return nil, BalanceSummary{}, err
	}
	defer rows.Close()
	items := []Balance{}
	total := BalanceSummary{}
	for rows.Next() {
		var item Balance
		if err = rows.Scan(&item.ID, &item.ItemID, &item.ItemCode, &item.ItemName, &item.ItemUnit, &item.CategoryName, &item.WarehouseID, &item.WarehouseName, &item.LocationID, &item.LocationName, &item.BatchNumber, &item.Quantity, &item.LockedQuantity, &item.AvailableQuantity, &item.UnitCost, &item.TotalCost, &item.Status, &item.ExpiryDate); err != nil {
			return nil, BalanceSummary{}, err
		}
		item.StatusDisplay = balanceStatusDisplay(item.Status)
		total.TotalQuantity += item.Quantity
		total.TotalValue += item.TotalCost
		items = append(items, item)
	}
	return items, total, rows.Err()
}

func (s MySQLStore) ListTransactions(ctx context.Context, filter TransactionFilter) ([]Transaction, error) {
	query := "SELECT t.id,t.transaction_type,t.transaction_code,i.code,i.name,w.name,COALESCE(l.name,''),t.batch_number,t.quantity,t.unit_cost,t.before_quantity,t.after_quantity,t.reference_type,t.reference_code,COALESCE(a.name,''),DATE_FORMAT(t.create_time,'%Y-%m-%d %H:%i:%s') FROM inventory_stock_transaction t JOIN inventory_item i ON i.id=t.item_id JOIN inventory_warehouse w ON w.id=t.warehouse_id LEFT JOIN inventory_warehouse_location l ON l.id=t.location_id LEFT JOIN mimu_admin a ON a.id=t.operator_id"
	where, args := transactionWhere(filter)
	rows, err := s.db.QueryContext(ctx, query+where+" ORDER BY t.create_time DESC,t.id DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Transaction{}
	for rows.Next() {
		var item Transaction
		if err = rows.Scan(&item.ID, &item.TransactionType, &item.TransactionCode, &item.ItemCode, &item.ItemName, &item.WarehouseName, &item.LocationName, &item.BatchNumber, &item.Quantity, &item.UnitCost, &item.BeforeQuantity, &item.AfterQuantity, &item.ReferenceType, &item.ReferenceCode, &item.OperatorName, &item.CreateTime); err != nil {
			return nil, err
		}
		item.TransactionTypeDisplay = transactionTypeDisplay(item.TransactionType)
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) ReportSummary(ctx context.Context, filter BalanceFilter) (ReportSummary, error) {
	items, total, err := s.ListBalances(ctx, filter)
	if err != nil {
		return ReportSummary{}, err
	}
	out := ReportSummary{TotalItems: len(items), TotalQuantity: total.TotalQuantity, TotalValue: total.TotalValue, ByCategory: []SummaryRow{}, ByWarehouse: []SummaryRow{}}
	category, warehouse := map[string]*SummaryRow{}, map[string]*SummaryRow{}
	for _, item := range items {
		if category[item.CategoryName] == nil {
			category[item.CategoryName] = &SummaryRow{Name: item.CategoryName}
		}
		category[item.CategoryName].Quantity += item.Quantity
		category[item.CategoryName].Value += item.TotalCost
		if warehouse[item.WarehouseName] == nil {
			warehouse[item.WarehouseName] = &SummaryRow{Name: item.WarehouseName}
		}
		warehouse[item.WarehouseName].Quantity += item.Quantity
		warehouse[item.WarehouseName].Value += item.TotalCost
	}
	for _, value := range category {
		out.ByCategory = append(out.ByCategory, *value)
	}
	for _, value := range warehouse {
		out.ByWarehouse = append(out.ByWarehouse, *value)
	}
	return out, nil
}
func (s MySQLStore) ReportTransactions(ctx context.Context, filter TransactionFilter) (TransactionReport, error) {
	items, err := s.ListTransactions(ctx, filter)
	if err != nil {
		return TransactionReport{}, err
	}
	out := TransactionReport{Transactions: items}
	for _, item := range items {
		if item.TransactionType == "stock_in" {
			out.TotalIn += item.Quantity
		}
		if item.TransactionType == "stock_out" {
			out.TotalOut += item.Quantity
		}
	}
	return out, nil
}

func (s MySQLStore) ReportValuation(ctx context.Context, warehouseID int64) (ValuationReport, error) {
	query := "SELECT v.id,i.code,i.name,w.name,COALESCE(l.name,''),v.batch_number,v.quantity,v.locked_quantity,v.available_quantity,v.unit_cost,v.total_cost,COALESCE(DATE_FORMAT(v.expiry_date,'%Y-%m-%d'),'') FROM inventory_inventory v JOIN inventory_item i ON i.id=v.item_id JOIN inventory_warehouse w ON w.id=v.warehouse_id LEFT JOIN inventory_warehouse_location l ON l.id=v.location_id WHERE v.quantity>0"
	args := []any{}
	if warehouseID > 0 {
		query += " AND v.warehouse_id=?"
		args = append(args, warehouseID)
	}
	rows, err := s.db.QueryContext(ctx, query+" ORDER BY i.code,w.code,v.batch_number", args...)
	if err != nil {
		return ValuationReport{}, err
	}
	defer rows.Close()
	out := ValuationReport{Batches: []ValuationBatch{}}
	for rows.Next() {
		var batch ValuationBatch
		if err := rows.Scan(&batch.InventoryID, &batch.ItemCode, &batch.ItemName, &batch.WarehouseName, &batch.LocationName, &batch.BatchNumber, &batch.Quantity, &batch.LockedQuantity, &batch.AvailableQuantity, &batch.UnitCost, &batch.TotalCost, &batch.ExpiryDate); err != nil {
			return ValuationReport{}, err
		}
		out.TotalValue += batch.TotalCost
		out.Batches = append(out.Batches, batch)
	}
	return out, rows.Err()
}

func balanceWhere(filter BalanceFilter) (string, []any) {
	clauses, args := []string{}, []any{}
	add := func(condition string, value any) { clauses, args = append(clauses, condition), append(args, value) }
	if filter.ItemID > 0 {
		add("v.item_id=?", filter.ItemID)
	}
	if filter.WarehouseID > 0 {
		add("v.warehouse_id=?", filter.WarehouseID)
	}
	if filter.LocationID > 0 {
		add("v.location_id=?", filter.LocationID)
	}
	if filter.CategoryID > 0 {
		add("i.category_id=?", filter.CategoryID)
	}
	if filter.ItemCode != "" {
		add("i.code LIKE CONCAT('%',?,'%')", filter.ItemCode)
	}
	if filter.ItemName != "" {
		add("i.name LIKE CONCAT('%',?,'%')", filter.ItemName)
	}
	if filter.Status != "" {
		add("v.status=?", filter.Status)
	}
	if len(clauses) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(clauses, " AND "), args
}

func transactionWhere(filter TransactionFilter) (string, []any) {
	clauses, args := []string{}, []any{}
	add := func(condition string, value any) { clauses, args = append(clauses, condition), append(args, value) }
	if filter.Type != "" {
		add("t.transaction_type=?", filter.Type)
	}
	if filter.ItemCode != "" {
		add("i.code LIKE CONCAT('%',?,'%')", filter.ItemCode)
	}
	if filter.StartDate != "" {
		add("DATE(t.create_time)>=?", filter.StartDate)
	}
	if filter.EndDate != "" {
		add("DATE(t.create_time)<=?", filter.EndDate)
	}
	if len(clauses) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(clauses, " AND "), args
}

var _ Store = MySQLStore{}
