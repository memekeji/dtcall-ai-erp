package productionscheduling

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

// Pending returns every active task in the requested scheduling window.  The
// optimizer itself remains pure so all strategy decisions are reproducible.
func (s MySQLStore) Pending(ctx context.Context, filter Filter) ([]Task, error) {
	rows, err := s.db.QueryContext(ctx, `
SELECT t.id,t.plan_id,t.name,t.code,p.priority,t.quantity,pr.standard_time,
       COALESCE(t.equipment_id,0),COALESCE(e.name,''),t.procedure_id,pr.name,
       t.plan_start_time,t.plan_end_time,COALESCE(p.plan_end_date,DATE(t.plan_end_time)),t.status,
       CASE WHEN t.quantity=0 THEN 0 ELSE t.completed_quantity/t.quantity END
FROM production_task t
JOIN production_plan p ON p.id=t.plan_id
JOIN production_procedure pr ON pr.id=t.procedure_id
LEFT JOIN production_equipment e ON e.id=t.equipment_id
WHERE t.status IN (1,2,3) AND t.plan_start_time <= ? AND t.plan_end_time >= ?
ORDER BY t.plan_start_time,t.id`, filter.End, filter.Start)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]Task, 0)
	for rows.Next() {
		var item Task
		if err = rows.Scan(&item.ID, &item.PlanID, &item.Name, &item.Code, &item.Priority, &item.Quantity, &item.StandardHours, &item.EquipmentID, &item.EquipmentName, &item.ProcedureID, &item.ProcedureName, &item.PlanStart, &item.PlanEnd, &item.DueDate, &item.Status, &item.CompletedRatio); err != nil {
			return nil, err
		}
		item.CompletedRatio = round(item.CompletedRatio * 100)
		items = append(items, item)
	}
	return items, rows.Err()
}
