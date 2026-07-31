package productionstatistics

import (
	"context"
	"database/sql"
	"math"
	"sort"
	"strings"
)

const laborHourlyRate = 50.0

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) Summary(ctx context.Context, filter Filter) (Summary, error) {
	summary := Summary{Period: period(filter)}
	where, args := planScope(filter, "p")
	if err := s.db.QueryRowContext(ctx, `SELECT COUNT(*),COALESCE(SUM(p.status=4),0),COALESCE(SUM(p.status=3),0),COALESCE(SUM(p.status=5),0) FROM production_plan p`+where, args...).Scan(&summary.Plans.Total, &summary.Plans.Completed, &summary.Plans.Active, &summary.Plans.Cancelled); err != nil {
		return Summary{}, err
	}
	taskQuery := `SELECT COUNT(*),COALESCE(SUM(t.status=3),0),COALESCE(SUM(t.quantity),0),COALESCE(SUM(t.completed_quantity),0),COALESCE(SUM(t.qualified_quantity),0) FROM production_task t JOIN production_plan p ON p.id=t.plan_id` + where
	if err := s.db.QueryRowContext(ctx, taskQuery, args...).Scan(&summary.Tasks.Total, &summary.Tasks.Completed, &summary.Production.TotalQuantity, &summary.Production.CompletedQuantity, &summary.Production.QualifiedQuantity); err != nil {
		return Summary{}, err
	}
	summary.Plans.CompletionRate = percent(float64(summary.Plans.Completed), float64(summary.Plans.Total))
	summary.Tasks.CompletionRate = percent(float64(summary.Tasks.Completed), float64(summary.Tasks.Total))
	summary.Production.CompletionRate = percent(summary.Production.CompletedQuantity, summary.Production.TotalQuantity)
	summary.Production.QualityRate = percent(summary.Production.QualifiedQuantity, summary.Production.CompletedQuantity)
	return summary, nil
}

func (s MySQLStore) Trend(ctx context.Context, filter Filter) ([]TrendPoint, error) {
	format := map[string]string{"day": "%Y-%m-%d", "hour": "%Y-%m-%d %H:00", "week": "%x-W%v", "month": "%Y-%m"}[filter.Granularity]
	rows, err := s.db.QueryContext(ctx, `SELECT DATE_FORMAT(actual_end_time,?),COUNT(*),COALESCE(SUM(completed_quantity),0),COALESCE(SUM(qualified_quantity),0) FROM production_task WHERE status=3 AND DATE(actual_end_time) BETWEEN ? AND ? GROUP BY DATE_FORMAT(actual_end_time,?) ORDER BY MIN(actual_end_time)`, format, filter.Start, filter.End, format)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	points := make([]TrendPoint, 0)
	for rows.Next() {
		var item TrendPoint
		if err = rows.Scan(&item.Date, &item.CompletedCount, &item.CompletedQuantity, &item.QualifiedQuantity); err != nil {
			return nil, err
		}
		item.QualityRate = percent(item.QualifiedQuantity, item.CompletedQuantity)
		points = append(points, item)
	}
	if err = rows.Err(); err != nil {
		return nil, err
	}
	if filter.Granularity != "day" {
		return points, nil
	}
	byDate := make(map[string]TrendPoint, len(points))
	for _, item := range points {
		byDate[item.Date] = item
	}
	filled := make([]TrendPoint, 0, int(filter.End.Sub(filter.Start).Hours()/24)+1)
	for day := filter.Start; !day.After(filter.End); day = day.AddDate(0, 0, 1) {
		key := day.Format("2006-01-02")
		item, found := byDate[key]
		if !found {
			item.Date = key
		}
		filled = append(filled, item)
	}
	return filled, nil
}

func (s MySQLStore) Quality(ctx context.Context, filter Filter) (QualityStatistics, error) {
	result := QualityStatistics{Period: period(filter), DefectDistribution: []DefectDistribution{}}
	query := `SELECT COUNT(*),COALESCE(SUM(result=1),0),COALESCE(SUM(result=2),0),COALESCE(SUM(result=3),0),COALESCE(SUM(check_quantity),0),COALESCE(SUM(qualified_quantity),0),COALESCE(SUM(defective_quantity),0) FROM production_quality_check WHERE DATE(check_time) BETWEEN ? AND ?`
	if err := s.db.QueryRowContext(ctx, query, filter.Start, filter.End).Scan(&result.Summary.TotalChecks, &result.Summary.QualifiedChecks, &result.Summary.UnqualifiedChecks, &result.Summary.PendingChecks, &result.Summary.TotalCheckedQuantity, &result.Summary.QualifiedQuantity, &result.Summary.UnqualifiedQuantity); err != nil {
		return QualityStatistics{}, err
	}
	result.Summary.OverallQualityRate = percent(result.Summary.QualifiedQuantity, result.Summary.TotalCheckedQuantity)
	result.Summary.FirstPassRate = percent(float64(result.Summary.QualifiedChecks), float64(result.Summary.TotalChecks))
	result.Summary.DefectRate = round(100 - result.Summary.OverallQualityRate)
	rows, err := s.db.QueryContext(ctx, `SELECT defect_description FROM production_quality_check WHERE result=2 AND defect_description<>'' AND DATE(check_time) BETWEEN ? AND ?`, filter.Start, filter.End)
	if err != nil {
		return QualityStatistics{}, err
	}
	defer rows.Close()
	counts := map[string]int64{}
	for rows.Next() {
		var description string
		if err = rows.Scan(&description); err != nil {
			return QualityStatistics{}, err
		}
		for _, defect := range strings.Split(description, ";") {
			if defect = strings.TrimSpace(defect); defect != "" {
				counts[defect]++
			}
		}
	}
	if err = rows.Err(); err != nil {
		return QualityStatistics{}, err
	}
	for defect, count := range counts {
		result.DefectDistribution = append(result.DefectDistribution, DefectDistribution{Defect: defect, Count: count})
	}
	sort.Slice(result.DefectDistribution, func(i, j int) bool {
		if result.DefectDistribution[i].Count == result.DefectDistribution[j].Count {
			return result.DefectDistribution[i].Defect < result.DefectDistribution[j].Defect
		}
		return result.DefectDistribution[i].Count > result.DefectDistribution[j].Count
	})
	if len(result.DefectDistribution) > 10 {
		result.DefectDistribution = result.DefectDistribution[:10]
	}
	return result, nil
}

func (s MySQLStore) Equipment(ctx context.Context, filter Filter) ([]EquipmentEfficiency, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT e.id,e.name,e.code,e.status,COUNT(t.id),COALESCE(SUM(t.status=3),0),COALESCE(SUM(TIMESTAMPDIFF(SECOND,t.plan_start_time,t.plan_end_time))/3600,0),COALESCE(SUM(CASE WHEN t.status=2 AND t.actual_start_time IS NOT NULL THEN TIMESTAMPDIFF(SECOND,t.actual_start_time,COALESCE(t.actual_end_time,NOW(6)))/3600 ELSE 0 END),0),COALESCE(SUM(t.qualified_quantity),0),COALESCE(SUM(t.quantity),0) FROM production_equipment e LEFT JOIN production_task t ON t.equipment_id=e.id AND t.status IN (1,2,3) AND DATE(t.plan_start_time) BETWEEN ? AND ? GROUP BY e.id,e.name,e.code,e.status ORDER BY e.id`, filter.Start, filter.End)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	days := math.Max(1, math.Floor(filter.End.Sub(filter.Start).Hours()/24)+1)
	items := make([]EquipmentEfficiency, 0)
	for rows.Next() {
		var item EquipmentEfficiency
		var running, good, total float64
		if err = rows.Scan(&item.EquipmentID, &item.EquipmentName, &item.EquipmentCode, &item.Status, &item.TotalTasks, &item.CompletedTasks, &item.TaskHours, &running, &good, &total); err != nil {
			return nil, err
		}
		item.StatusDisplay = equipmentStatus(item.Status)
		item.TaskHours = round(item.TaskHours)
		item.UtilizationRate = round(math.Min(item.TaskHours/160*100, 100))
		item.Availability = percent(item.TaskHours, days*24)
		item.Performance = percent(running, item.TaskHours)
		item.Quality = percent(good, total)
		item.OEE = round(item.Availability * item.Performance * item.Quality / 10000)
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) Labor(ctx context.Context, filter Filter) ([]LaborEfficiency, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT a.id,COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(d.name,''),COUNT(t.id),COALESCE(SUM(t.completed_quantity),0),COALESCE(SUM(t.qualified_quantity),0),COALESCE(SUM(CASE WHEN t.actual_start_time IS NOT NULL THEN TIMESTAMPDIFF(SECOND,t.actual_start_time,t.actual_end_time)/3600 ELSE 0 END),0),COALESCE(GROUP_CONCAT(DISTINCT p.name ORDER BY p.name SEPARATOR ','),'') FROM production_task t JOIN mimu_admin a ON a.id=t.assignee_id LEFT JOIN department_department d ON d.id=a.did LEFT JOIN production_procedure p ON p.id=t.procedure_id WHERE t.status=3 AND DATE(t.actual_end_time) BETWEEN ? AND ? GROUP BY a.id,a.name,a.username,d.name`, filter.Start, filter.End)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]LaborEfficiency, 0)
	for rows.Next() {
		var item LaborEfficiency
		var procedures string
		if err = rows.Scan(&item.UserID, &item.UserName, &item.Department, &item.CompletedTasks, &item.CompletedQuantity, &item.QualifiedQuantity, &item.TotalHours, &procedures); err != nil {
			return nil, err
		}
		item.TotalHours = round(item.TotalHours)
		item.AvgOutputPerHour = percent(item.CompletedQuantity, item.TotalHours) / 100
		item.QualityRate = percent(item.QualifiedQuantity, item.CompletedQuantity)
		if procedures != "" {
			item.Procedures = strings.Split(procedures, ",")
		} else {
			item.Procedures = []string{}
		}
		items = append(items, item)
	}
	if err = rows.Err(); err != nil {
		return nil, err
	}
	sort.Slice(items, func(i, j int) bool { return items[i].AvgOutputPerHour > items[j].AvgOutputPerHour })
	return items, nil
}

func (s MySQLStore) Cost(ctx context.Context, filter Filter) (CostAnalysis, error) {
	result := CostAnalysis{Period: period(filter)}
	if err := s.db.QueryRowContext(ctx, `SELECT COALESCE(SUM(total_amount),0),COUNT(*) FROM production_material_issue WHERE status=3 AND issue_date BETWEEN ? AND ?`, filter.Start, filter.End).Scan(&result.MaterialCost.Total, &result.MaterialCost.Count); err != nil {
		return CostAnalysis{}, err
	}
	if err := s.db.QueryRowContext(ctx, `SELECT COALESCE(SUM(CASE WHEN actual_start_time IS NOT NULL AND actual_end_time IS NOT NULL THEN TIMESTAMPDIFF(SECOND,actual_start_time,actual_end_time)/3600 ELSE 0 END),0),COALESCE(SUM(qualified_quantity),0) FROM production_task WHERE status=3 AND DATE(actual_end_time) BETWEEN ? AND ?`, filter.Start, filter.End).Scan(&result.LaborCost.TotalHours, &result.CompletedUnits); err != nil {
		return CostAnalysis{}, err
	}
	result.LaborCost.TotalHours = round(result.LaborCost.TotalHours)
	result.LaborCost.HourlyRate = laborHourlyRate
	result.LaborCost.Total = round(result.LaborCost.TotalHours * laborHourlyRate)
	if err := s.db.QueryRowContext(ctx, `SELECT COALESCE(SUM(cost),0),COUNT(*) FROM production_resource_consumption WHERE DATE(consumption_time) BETWEEN ? AND ?`, filter.Start, filter.End).Scan(&result.OverheadCost.Total, &result.OverheadCost.Count); err != nil {
		return CostAnalysis{}, err
	}
	result.TotalCost = round(result.MaterialCost.Total + result.LaborCost.Total + result.OverheadCost.Total)
	result.UnitCost = round(result.TotalCost / nonZero(result.CompletedUnits))
	if result.CompletedUnits == 0 {
		result.UnitCost = 0
	}
	result.CostBreakdown = CostBreakdown{Material: percent(result.MaterialCost.Total, result.TotalCost), Labor: percent(result.LaborCost.Total, result.TotalCost), Overhead: percent(result.OverheadCost.Total, result.TotalCost)}
	return result, nil
}

func (s MySQLStore) Delivery(ctx context.Context, filter Filter) (DeliveryStatistics, error) {
	result := DeliveryStatistics{Period: period(filter)}
	query := `SELECT COUNT(*),COALESCE(SUM(actual_end_date<=plan_end_date),0),COALESCE(AVG(CASE WHEN actual_end_date>plan_end_date THEN DATEDIFF(actual_end_date,plan_end_date) END),0),COALESCE(MAX(CASE WHEN actual_end_date>plan_end_date THEN DATEDIFF(actual_end_date,plan_end_date) ELSE 0 END),0) FROM production_plan WHERE status=4 AND actual_end_date BETWEEN ? AND ?`
	if err := s.db.QueryRowContext(ctx, query, filter.Start, filter.End).Scan(&result.TotalCompleted, &result.OnTimeCount, &result.AverageDelayDays, &result.MaxDelayDays); err != nil {
		return DeliveryStatistics{}, err
	}
	result.OnTimeRate = percent(float64(result.OnTimeCount), float64(result.TotalCompleted))
	result.DelayedCount = result.TotalCompleted - result.OnTimeCount
	result.AverageDelayDays = round(result.AverageDelayDays)
	return result, nil
}

func planScope(filter Filter, alias string) (string, []any) {
	where := " WHERE " + alias + ".plan_start_date BETWEEN ? AND ?"
	args := []any{filter.Start, filter.End}
	if filter.DepartmentID > 0 {
		where += " AND " + alias + ".department_id=?"
		args = append(args, filter.DepartmentID)
	}
	return where, args
}
func percent(numerator, denominator float64) float64 {
	if denominator == 0 {
		return 0
	}
	return round(numerator / denominator * 100)
}
func round(value float64) float64 { return math.Round(value*100) / 100 }
func nonZero(value float64) float64 {
	if value == 0 {
		return 1
	}
	return value
}
func equipmentStatus(status int) string {
	switch status {
	case 1:
		return "正常"
	case 2:
		return "维修中"
	case 3:
		return "停用"
	default:
		return "未知"
	}
}
