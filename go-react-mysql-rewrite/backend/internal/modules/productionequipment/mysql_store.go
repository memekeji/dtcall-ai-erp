package productionequipment

import (
	"context"
	"database/sql"
	"fmt"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context) ([]Equipment, error) {
	rows, e := s.db.QueryContext(c, "SELECT id,name,code,model,manufacturer,location,status,COALESCE(responsible_person_id,0),maintenance_cycle,description FROM production_equipment ORDER BY id DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Equipment{}
	for rows.Next() {
		var x Equipment
		if e := rows.Scan(&x.ID, &x.Name, &x.Code, &x.Model, &x.Manufacturer, &x.Location, &x.Status, &x.ResponsiblePersonID, &x.MaintenanceCycle, &x.Description); e != nil {
			return nil, e
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) Create(c context.Context, v Input) (int64, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO production_equipment(name,code,model,manufacturer,location,status,responsible_person_id,maintenance_cycle,description,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", v.Name, v.Code, v.Model, v.Manufacturer, v.Location, v.Status, nilID(v.ResponsiblePersonID), v.MaintenanceCycle, v.Description)
	if e != nil {
		return 0, e
	}
	return r.LastInsertId()
}
func (s MySQLStore) Update(c context.Context, id int64, v Input) error {
	r, e := s.db.ExecContext(c, "UPDATE production_equipment SET name=?,code=?,model=?,manufacturer=?,location=?,status=?,responsible_person_id=?,maintenance_cycle=?,description=?,update_time=NOW(6) WHERE id=?", v.Name, v.Code, v.Model, v.Manufacturer, v.Location, v.Status, nilID(v.ResponsiblePersonID), v.MaintenanceCycle, v.Description, id)
	return affected(r, e)
}
func (s MySQLStore) Delete(c context.Context, id int64) error {
	r, e := s.db.ExecContext(c, "DELETE FROM production_equipment WHERE id=?", id)
	return affected(r, e)
}
func nilID(v int64) any {
	if v == 0 {
		return nil
	}
	return v
}
func affected(r sql.Result, e error) error {
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil || n == 0 {
		return sql.ErrNoRows
	}
	return nil
}

func (s MySQLStore) Monitor(ctx context.Context) ([]MonitorStatus, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id FROM production_equipment ORDER BY id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []MonitorStatus{}
	for rows.Next() {
		var id int64
		if err := rows.Scan(&id); err != nil {
			return nil, err
		}
		item, err := s.Status(ctx, id)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Status(ctx context.Context, equipmentID int64) (MonitorStatus, error) {
	var item MonitorStatus
	err := s.db.QueryRowContext(ctx, "SELECT e.id,e.name,e.code,e.model,e.manufacturer,e.location,e.status,CASE e.status WHEN 1 THEN '正常' WHEN 2 THEN '维修中' WHEN 3 THEN '停用' WHEN 4 THEN '报废' ELSE '未知' END,COALESCE(d.name,''),COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(e.responsible_person_id,0),e.maintenance_cycle,e.description FROM production_equipment e LEFT JOIN department_department d ON d.id=e.department_id LEFT JOIN mimu_admin a ON a.id=e.responsible_person_id WHERE e.id=?", equipmentID).Scan(&item.Equipment.ID, &item.Equipment.Name, &item.Equipment.Code, &item.Equipment.Model, &item.Equipment.Manufacturer, &item.Equipment.Location, &item.Equipment.Status, &item.Equipment.StatusDisplay, &item.Equipment.Department, &item.Equipment.ResponsiblePerson, &item.Equipment.ResponsiblePersonID, &item.Equipment.MaintenanceCycle, &item.Equipment.Description)
	if err != nil {
		return item, err
	}
	item.MonitoringStatus = "inactive"
	if item.Equipment.Status == 1 {
		item.MonitoringStatus = "active"
	}
	var task MonitorTask
	err = s.db.QueryRowContext(ctx, "SELECT t.id,t.name,t.code,CASE WHEN t.quantity>0 THEN ROUND(t.completed_quantity/t.quantity*100,2) ELSE 0 END,COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(DATE_FORMAT(t.actual_start_time,'%Y-%m-%dT%H:%i:%s'),'') FROM production_task t LEFT JOIN mimu_admin a ON a.id=t.assignee_id WHERE t.equipment_id=? AND t.status=2 ORDER BY t.actual_start_time,t.id LIMIT 1", equipmentID).Scan(&task.ID, &task.Name, &task.Code, &task.Progress, &task.Assignee, &task.StartTime)
	if err == nil {
		item.CurrentTask = &task
	} else if err != sql.ErrNoRows {
		return item, err
	}
	history, err := s.latestData(ctx, equipmentID)
	if err != nil {
		return item, err
	}
	if history != nil {
		item.LatestData = history
	}
	if err := s.persistDefaultAlerts(ctx, item); err != nil {
		return item, err
	}
	alerts, err := s.Alerts(ctx, AlertFilter{EquipmentID: equipmentID})
	if err != nil {
		return item, err
	}
	item.Alerts = []Alert{}
	for _, alert := range alerts {
		if !alert.Acknowledged {
			item.Alerts = append(item.Alerts, alert)
		}
	}
	return item, nil
}
func (s MySQLStore) latestData(ctx context.Context, equipmentID int64) (*DataPoint, error) {
	var item DataPoint
	err := s.db.QueryRowContext(ctx, "SELECT metric_name,metric_value,metric_unit,DATE_FORMAT(timestamp,'%Y-%m-%dT%H:%i:%s'),quality FROM production_data_point WHERE equipment_id=? ORDER BY timestamp DESC,id DESC LIMIT 1", equipmentID).Scan(&item.MetricName, &item.MetricValue, &item.MetricUnit, &item.Timestamp, &item.Quality)
	if err == nil {
		return &item, nil
	}
	if err != sql.ErrNoRows {
		return nil, err
	}
	var normal bool
	err = s.db.QueryRowContext(ctx, "SELECT parameter_name,parameter_value,unit,DATE_FORMAT(collect_time,'%Y-%m-%dT%H:%i:%s'),is_normal FROM production_data_collection WHERE equipment_id=? ORDER BY collect_time DESC,id DESC LIMIT 1", equipmentID).Scan(&item.ParameterName, &item.ParameterValue, &item.Unit, &item.Timestamp, &normal)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	item.IsNormal = &normal
	return &item, nil
}
func (s MySQLStore) History(ctx context.Context, equipmentID int64, filter HistoryFilter) ([]DataPoint, error) {
	where, args := " WHERE equipment_id=?", []any{equipmentID}
	if filter.MetricName != "" {
		where += " AND metric_name=?"
		args = append(args, filter.MetricName)
	}
	if filter.StartTime != "" {
		where += " AND timestamp>=?"
		args = append(args, filter.StartTime)
	}
	if filter.EndTime != "" {
		where += " AND timestamp<=?"
		args = append(args, filter.EndTime)
	}
	if filter.StartTime == "" {
		where += " AND timestamp>=DATE_SUB(NOW(6),INTERVAL 24 HOUR)"
	}
	if filter.EndTime == "" {
		where += " AND timestamp<=NOW(6)"
	}
	if filter.Limit < 1 {
		filter.Limit = 500
	}
	args = append(args, filter.Limit)
	rows, err := s.db.QueryContext(ctx, "SELECT metric_name,metric_value,metric_unit,DATE_FORMAT(timestamp,'%Y-%m-%dT%H:%i:%s'),quality FROM production_data_point"+where+" ORDER BY timestamp DESC LIMIT ?", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []DataPoint{}
	for rows.Next() {
		var item DataPoint
		if err := rows.Scan(&item.MetricName, &item.MetricValue, &item.MetricUnit, &item.Timestamp, &item.Quality); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) OEE(ctx context.Context, equipmentID int64, period DateRange) (OEE, error) {
	start, end := period.Start, period.End
	now := time.Now()
	if start == "" {
		start = now.Format("2006-01-02")
	}
	if end == "" {
		end = start
	}
	startDate, err := time.Parse("2006-01-02", start)
	if err != nil {
		return OEE{}, err
	}
	endDate, err := time.Parse("2006-01-02", end)
	if err != nil || endDate.Before(startDate) {
		return OEE{}, fmt.Errorf("invalid date range")
	}
	item := OEE{EquipmentID: equipmentID, Period: OEEPeriod{Start: start, End: end, Days: int(endDate.Sub(startDate).Hours()/24) + 1}}
	if err := s.db.QueryRowContext(ctx, "SELECT name FROM production_equipment WHERE id=?", equipmentID).Scan(&item.EquipmentName); err != nil {
		return item, err
	}
	var planned, actual, total, good float64
	err = s.db.QueryRowContext(ctx, "SELECT COALESCE(SUM(TIMESTAMPDIFF(SECOND,plan_start_time,plan_end_time))/3600,0),COALESCE(SUM(CASE WHEN status=2 AND actual_start_time IS NOT NULL THEN TIMESTAMPDIFF(SECOND,actual_start_time,COALESCE(actual_end_time,NOW(6))) ELSE 0 END)/3600,0),COALESCE(SUM(quantity),0),COALESCE(SUM(qualified_quantity),0) FROM production_task WHERE equipment_id=? AND status IN (1,2,3) AND DATE(plan_start_time)>=? AND DATE(plan_start_time)<=?", equipmentID, start, end).Scan(&planned, &actual, &total, &good)
	if err != nil {
		return item, err
	}
	available := float64(item.Period.Days * 24)
	item.PlannedProductionHours, item.ActualProductionHours, item.TotalUnits, item.GoodUnits, item.DefectUnits = planned, actual, total, good, total-good
	if available > 0 {
		item.Availability = planned / available * 100
	}
	if planned > 0 {
		item.Performance = actual / planned * 100
	}
	if total > 0 {
		item.Quality = good / total * 100
	}
	item.OEE = round2(item.Availability * item.Performance * item.Quality / 10000)
	item.Availability, item.Performance, item.Quality = round2(item.Availability), round2(item.Performance), round2(item.Quality)
	item.PlannedProductionHours, item.ActualProductionHours = round2(item.PlannedProductionHours), round2(item.ActualProductionHours)
	return item, nil
}

func round2(value float64) float64 {
	return float64(int(value*100+0.5)) / 100
}

func (s MySQLStore) persistDefaultAlerts(ctx context.Context, item MonitorStatus) error {
	for _, candidate := range defaultAlertCandidates(item) {
		var count int
		if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM production_equipment_alert WHERE equipment_id=? AND rule_id=? AND acknowledged=0 AND timestamp>=DATE_SUB(NOW(6),INTERVAL ? SECOND)", item.Equipment.ID, candidate.RuleID, candidate.CooldownSeconds).Scan(&count); err != nil {
			return err
		}
		if count > 0 {
			continue
		}
		id := fmt.Sprintf("%d_%s_%d", item.Equipment.ID, candidate.RuleID, time.Now().Unix())
		if _, err := s.db.ExecContext(ctx, "INSERT INTO production_equipment_alert(id,equipment_id,rule_id,name,message,severity,timestamp,acknowledged) VALUES(?,?,?,?,?,?,NOW(6),0)", id, item.Equipment.ID, candidate.RuleID, candidate.Name, candidate.Message, candidate.Severity); err != nil {
			return err
		}
	}
	return nil
}
func (s MySQLStore) Progress(ctx context.Context, filter ProgressFilter) (Progress, error) {
	where, args := " WHERE 1=1", []any{}
	if filter.PlanID > 0 {
		where += " AND plan_id=?"
		args = append(args, filter.PlanID)
	}
	if filter.TaskID > 0 {
		where += " AND id=?"
		args = append(args, filter.TaskID)
	}
	item := Progress{PlanID: filter.PlanID, TaskID: filter.TaskID, StatusCounts: map[string]int{"pending": 0, "running": 0, "completed": 0, "suspended": 0}}
	var pending, running, completed, suspended int
	err := s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(quantity),0),COALESCE(SUM(completed_quantity),0),COALESCE(SUM(qualified_quantity),0),COALESCE(SUM(status=1),0),COALESCE(SUM(status=2),0),COALESCE(SUM(status=3),0),COALESCE(SUM(status IN (4,6)),0) FROM production_task"+where, args...).Scan(&item.TotalTasks, &item.TotalQuantity, &item.CompletedQuantity, &item.QualifiedQuantity, &pending, &running, &completed, &suspended)
	if err != nil {
		return item, err
	}
	item.StatusCounts["pending"], item.StatusCounts["running"], item.StatusCounts["completed"], item.StatusCounts["suspended"] = pending, running, completed, suspended
	if item.TotalQuantity > 0 {
		item.ProgressRate = item.CompletedQuantity / item.TotalQuantity * 100
	}
	if item.CompletedQuantity > 0 {
		item.QualityRate = item.QualifiedQuantity / item.CompletedQuantity * 100
	}
	return item, nil
}
func (s MySQLStore) Alerts(ctx context.Context, filter AlertFilter) ([]Alert, error) {
	where, args := " WHERE 1=1", []any{}
	if filter.EquipmentID > 0 {
		where += " AND a.equipment_id=?"
		args = append(args, filter.EquipmentID)
	}
	if filter.Severity != "" {
		where += " AND a.severity=?"
		args = append(args, filter.Severity)
	}
	if days, ok := map[string]int{"today": 1, "week": 7, "month": 30}[filter.TimeRange]; ok {
		where += " AND a.timestamp>=DATE_SUB(NOW(6),INTERVAL ? DAY)"
		args = append(args, days)
	}
	rows, err := s.db.QueryContext(ctx, "SELECT a.id,a.equipment_id,COALESCE(e.name,''),a.rule_id,a.name,a.message,a.severity,DATE_FORMAT(a.timestamp,'%Y-%m-%dT%H:%i:%s'),a.acknowledged,COALESCE(a.acknowledged_by,0),COALESCE(DATE_FORMAT(a.acknowledged_time,'%Y-%m-%dT%H:%i:%s'),'') FROM production_equipment_alert a LEFT JOIN production_equipment e ON e.id=a.equipment_id"+where+" ORDER BY a.timestamp DESC LIMIT 50", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Alert{}
	for rows.Next() {
		var item Alert
		if err := rows.Scan(&item.ID, &item.EquipmentID, &item.EquipmentName, &item.RuleID, &item.Name, &item.Message, &item.Severity, &item.Timestamp, &item.Acknowledged, &item.AcknowledgedBy, &item.AcknowledgedTime); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Acknowledge(ctx context.Context, alertID string, userID int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE production_equipment_alert SET acknowledged=1,acknowledged_by=?,acknowledged_time=NOW(6) WHERE id=?", nilID(userID), strings.TrimSpace(alertID))
	return affected(result, err)
}

var _ Store = MySQLStore{}
