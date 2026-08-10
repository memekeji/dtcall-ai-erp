package supplychaincore

import (
	"context"
	"fmt"
	"sort"
)

type InventoryItemSnapshot struct {
	Code, Name                              string
	TotalQuantity, AvailableQuantity        float64
	SafetyStock, ReorderPoint, StandardCost float64
}

type InventoryRiskRow struct {
	ItemCode          string  `json:"item_code"`
	ItemName          string  `json:"item_name"`
	TotalQuantity     float64 `json:"total_quantity"`
	AvailableQuantity float64 `json:"available_quantity"`
	SafetyStock       float64 `json:"safety_stock"`
	ReorderPoint      float64 `json:"reorder_point"`
	CoverageGap       float64 `json:"coverage_gap"`
	RiskLevel         string  `json:"risk_level"`
	Status            string  `json:"status"`
}

type InventoryValueRow struct {
	ItemCode          string  `json:"item_code"`
	ItemName          string  `json:"item_name"`
	TotalQuantity     float64 `json:"total_qty"`
	AvailableQuantity float64 `json:"avail_qty"`
	StandardCost      float64 `json:"standard_cost"`
	ItemValue         float64 `json:"item_value"`
	CumulativePct     float64 `json:"cumulative_pct"`
	ABCClass          string  `json:"abc_class"`
	DeadStock         bool    `json:"is_dead_stock"`
}

type InventoryAnalysisResult struct {
	RiskRows          []InventoryRiskRow  `json:"risk_rows"`
	HighRiskCount     int                 `json:"high_risk_count"`
	MediumRiskCount   int                 `json:"medium_risk_count"`
	TotalItems        int                 `json:"total_items"`
	ValueRows         []InventoryValueRow `json:"value_rows"`
	TotalValue        string              `json:"total_value"`
	DeadStockCount    int                 `json:"dead_stock_count"`
	DeadStockValue    string              `json:"dead_stock_value"`
	SafetyBreachCount int                 `json:"safety_breach_count"`
	ClassACount       int                 `json:"class_a_count"`
	ClassBCount       int                 `json:"class_b_count"`
	ClassCCount       int                 `json:"class_c_count"`
}

type InventoryAnalysisStore interface {
	InventoryAnalysis(context.Context) (InventoryAnalysisResult, error)
}

func BuildInventoryAnalysis(items []InventoryItemSnapshot, moved map[string]bool) InventoryAnalysisResult {
	sorted := append([]InventoryItemSnapshot(nil), items...)
	sort.SliceStable(sorted, func(i, j int) bool { return sorted[i].Code < sorted[j].Code })
	result := InventoryAnalysisResult{RiskRows: make([]InventoryRiskRow, 0, len(sorted)), TotalItems: len(sorted)}
	for _, item := range sorted {
		level, status := "low", "库存正常"
		if item.SafetyStock > 0 && item.AvailableQuantity <= item.SafetyStock {
			level, status = "high", "低于安全库存"
		} else if item.ReorderPoint > 0 && item.AvailableQuantity <= item.ReorderPoint {
			level, status = "medium", "接近再订货点"
		}
		gap := item.SafetyStock - item.AvailableQuantity
		if gap < 0 {
			gap = 0
		}
		result.RiskRows = append(result.RiskRows, InventoryRiskRow{ItemCode: item.Code, ItemName: item.Name, TotalQuantity: item.TotalQuantity, AvailableQuantity: item.AvailableQuantity, SafetyStock: item.SafetyStock, ReorderPoint: item.ReorderPoint, RiskLevel: level, Status: status, CoverageGap: gap})
		if level == "high" {
			result.HighRiskCount++
		} else if level == "medium" {
			result.MediumRiskCount++
		}
	}
	result.ValueRows = make([]InventoryValueRow, 0, len(sorted))
	totalValue := 0.0
	for _, item := range sorted {
		value := item.AvailableQuantity * item.StandardCost
		totalValue += value
		result.ValueRows = append(result.ValueRows, InventoryValueRow{ItemCode: item.Code, ItemName: item.Name, TotalQuantity: item.TotalQuantity, AvailableQuantity: item.AvailableQuantity, StandardCost: item.StandardCost, ItemValue: value, DeadStock: !moved[item.Code] && item.AvailableQuantity > 0})
	}
	sort.SliceStable(result.ValueRows, func(i, j int) bool { return result.ValueRows[i].ItemValue > result.ValueRows[j].ItemValue })
	cumulative := 0.0
	for i := range result.ValueRows {
		cumulative += result.ValueRows[i].ItemValue
		pct := 0.0
		if totalValue > 0 {
			pct = cumulative / totalValue * 100
		}
		result.ValueRows[i].CumulativePct = floatRound(pct, 1)
		switch {
		case pct <= 70:
			result.ValueRows[i].ABCClass = "A"
			result.ClassACount++
		case pct <= 90:
			result.ValueRows[i].ABCClass = "B"
			result.ClassBCount++
		default:
			result.ValueRows[i].ABCClass = "C"
			result.ClassCCount++
		}
		if result.ValueRows[i].DeadStock {
			result.DeadStockCount++
			result.DeadStockValue = fmt.Sprintf("%.2f", parseInventoryAmount(result.DeadStockValue)+result.ValueRows[i].ItemValue)
		}
		if result.ValueRows[i].AvailableQuantity <= 0 || result.ValueRows[i].AvailableQuantity <= itemSafety(sorted, result.ValueRows[i].ItemCode) {
			result.SafetyBreachCount++
		}
	}
	result.TotalValue = fmt.Sprintf("%.2f", totalValue)
	return result
}

func parseInventoryAmount(value string) float64 {
	var amount float64
	_, _ = fmt.Sscanf(value, "%f", &amount)
	return amount
}

func itemSafety(items []InventoryItemSnapshot, code string) float64 {
	for _, item := range items {
		if item.Code == code {
			return item.SafetyStock
		}
	}
	return 0
}
func floatRound(v float64, digits int) float64 {
	p := 1.0
	for i := 0; i < digits; i++ {
		p *= 10
	}
	return float64(int(v*p+0.5)) / p
}

func (s MySQLStore) InventoryAnalysis(ctx context.Context) (InventoryAnalysisResult, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT i.code,i.name,COALESCE(SUM(v.quantity),0),COALESCE(SUM(v.available_quantity),0),COALESCE(i.safety_stock,0),COALESCE(i.reorder_point,0),COALESCE(i.standard_cost,0),EXISTS(SELECT 1 FROM inventory_stock_transaction t WHERE t.item_id=i.id AND t.create_time>=DATE_SUB(NOW(),INTERVAL 90 DAY)) FROM inventory_item i LEFT JOIN inventory_inventory v ON v.item_id=i.id GROUP BY i.id,i.code,i.name,i.safety_stock,i.reorder_point,i.standard_cost ORDER BY i.code`)
	if err != nil {
		return InventoryAnalysisResult{}, err
	}
	defer rows.Close()
	items := []InventoryItemSnapshot{}
	moved := map[string]bool{}
	for rows.Next() {
		var item InventoryItemSnapshot
		var wasMoved bool
		if err := rows.Scan(&item.Code, &item.Name, &item.TotalQuantity, &item.AvailableQuantity, &item.SafetyStock, &item.ReorderPoint, &item.StandardCost, &wasMoved); err != nil {
			return InventoryAnalysisResult{}, err
		}
		items = append(items, item)
		moved[item.Code] = wasMoved
	}
	if err := rows.Err(); err != nil {
		return InventoryAnalysisResult{}, err
	}
	return BuildInventoryAnalysis(items, moved), nil
}

var _ InventoryAnalysisStore = MySQLStore{}
