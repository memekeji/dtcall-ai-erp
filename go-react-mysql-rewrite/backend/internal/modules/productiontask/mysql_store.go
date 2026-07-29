package productiontask

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }
func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, filter Filter) ([]Task, int, error) {
	where, args := taskScope(filter); var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM production_task t"+where, args...).Scan(&count); err != nil { return nil, 0, err }
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, taskSelect+where+" ORDER BY t.create_time DESC,t.id DESC LIMIT ? OFFSET ?", args...); if err != nil { return nil, 0, err }; defer rows.Close()
	items := []Task{}
	for rows.Next() { var item Task; if err := rows.Scan(&item.ID, &item.PlanID, &item.PlanName, &item.Name, &item.Code, &item.ProcedureID, &item.ProcedureName, &item.EquipmentID, &item.EquipmentName, &item.AssigneeID, &item.AssigneeName, &item.Quantity, &item.CompletedQuantity, &item.QualifiedQuantity, &item.DefectiveQuantity, &item.CompletionRate, &item.PlanStartTime, &item.PlanEndTime, &item.ActualStartTime, &item.ActualEndTime, &item.Status, &item.Description, &item.SuspendReason, &item.CreateTime); err != nil { return nil, 0, err }; item.StatusDisplay = statusDisplay(item.Status); items = append(items, item) }
	return items, count, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Task, error) { result, err := s.db.ExecContext(ctx, "INSERT INTO production_task (plan_id,name,code,procedure_id,equipment_id,quantity,completed_quantity,qualified_quantity,defective_quantity,plan_start_time,plan_end_time,status,assignee_id,description,creator_id,create_time,update_time) VALUES (?,?,?,?,?,?,0,0,0,?,?,?,?,?,?,NOW(6),NOW(6))", input.PlanID, input.Name, input.Code, input.ProcedureID, nullableID(input.EquipmentID), input.Quantity, input.PlanStartTime, input.PlanEndTime, input.Status, nullableID(input.AssigneeID), input.Description, userID); if err != nil { return Task{}, err }; id, err := result.LastInsertId(); return Task{ID: id, Name: input.Name, Code: input.Code}, err }
func (s MySQLStore) Update(ctx context.Context, _ int64, id int64, input Input) error { result, err := s.db.ExecContext(ctx, "UPDATE production_task SET plan_id=?,name=?,code=?,procedure_id=?,equipment_id=?,quantity=?,plan_start_time=?,plan_end_time=?,status=?,assignee_id=?,description=?,update_time=NOW(6) WHERE id=?", input.PlanID, input.Name, input.Code, input.ProcedureID, nullableID(input.EquipmentID), input.Quantity, input.PlanStartTime, input.PlanEndTime, input.Status, nullableID(input.AssigneeID), input.Description, id); return affected(result, err) }
func (s MySQLStore) Delete(ctx context.Context, _ int64, id int64) error { result, err := s.db.ExecContext(ctx, "DELETE FROM production_task WHERE id=?", id); return affected(result, err) }
func (s MySQLStore) Transition(ctx context.Context, userID, id int64, action, reason string) error {
	var result sql.Result; var err error
	switch action {
	case "start": result, err = s.db.ExecContext(ctx, "UPDATE production_task SET status=2,actual_start_time=COALESCE(actual_start_time,NOW(6)),update_time=NOW(6) WHERE id=? AND status=1", id)
	case "complete": result, err = s.db.ExecContext(ctx, "UPDATE production_task SET status=3,actual_end_time=NOW(6),completed_quantity=quantity,qualified_quantity=quantity,defective_quantity=0,update_time=NOW(6) WHERE id=? AND status=2", id)
	case "suspend": result, err = s.db.ExecContext(ctx, "UPDATE production_task SET status=6,suspended_by=?,suspended_time=NOW(6),suspend_reason=?,update_time=NOW(6) WHERE id=? AND status IN (1,2)", userID, reason, id)
	case "resume": result, err = s.db.ExecContext(ctx, "UPDATE production_task SET status=2,suspended_by=NULL,suspended_time=NULL,suspend_reason='',update_time=NOW(6) WHERE id=? AND status=6", id)
	default: return sql.ErrNoRows
	}
	return affected(result, err)
}
func taskScope(filter Filter) (string, []any) { where, args := " WHERE 1=1", []any{}; if filter.Status > 0 { where += " AND t.status=?"; args = append(args, filter.Status) }; if filter.AssigneeID > 0 { where += " AND t.assignee_id=?"; args = append(args, filter.AssigneeID) }; if filter.EquipmentID > 0 { where += " AND t.equipment_id=?"; args = append(args, filter.EquipmentID) }; if filter.Search != "" { value := "%" + filter.Search + "%"; where += " AND (t.name LIKE ? OR t.code LIKE ? OR p.name LIKE ? OR p.code LIKE ? OR procedure.name LIKE ? OR equipment.name LIKE ? OR admin.username LIKE ?)"; args = append(args, value, value, value, value, value, value, value) }; return where, args }
func nullableID(value int64) any { if value == 0 { return nil }; return value }
func affected(result sql.Result, err error) error { if err != nil { return err }; count, err := result.RowsAffected(); if err != nil || count == 0 { return sql.ErrNoRows }; return nil }
func statusDisplay(value int) string { return map[int]string{1: "待开始", 2: "进行中", 3: "已完成", 4: "已暂停", 5: "已取消", 6: "已挂起"}[value] }
const taskSelect = `SELECT t.id,t.plan_id,p.name,t.name,t.code,t.procedure_id,procedure.name,COALESCE(t.equipment_id,0),COALESCE(equipment.name,''),COALESCE(t.assignee_id,0),COALESCE(NULLIF(admin.name,''),admin.username,''),CAST(t.quantity AS CHAR),CAST(t.completed_quantity AS CHAR),CAST(t.qualified_quantity AS CHAR),CAST(t.defective_quantity AS CHAR),CASE WHEN t.quantity>0 THEN ROUND(t.completed_quantity/t.quantity*100,2) ELSE 0 END,DATE_FORMAT(t.plan_start_time,'%Y-%m-%dT%H:%i'),DATE_FORMAT(t.plan_end_time,'%Y-%m-%dT%H:%i'),COALESCE(DATE_FORMAT(t.actual_start_time,'%Y-%m-%dT%H:%i'),''),COALESCE(DATE_FORMAT(t.actual_end_time,'%Y-%m-%dT%H:%i'),''),t.status,t.description,t.suspend_reason,DATE_FORMAT(t.create_time,'%Y-%m-%d %H:%i') FROM production_task t JOIN production_plan p ON p.id=t.plan_id JOIN production_procedure procedure ON procedure.id=t.procedure_id LEFT JOIN production_equipment equipment ON equipment.id=t.equipment_id LEFT JOIN mimu_admin admin ON admin.id=t.assignee_id`
var _ Store = MySQLStore{}
