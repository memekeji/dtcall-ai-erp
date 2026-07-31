package productiondayplan

import (
	"context"
	"database/sql"
	"errors"
)

var ErrInvalidStatus = errors.New("invalid production line day plan status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, filter Filter) ([]DayPlan, int, error) {
	where, args := scope(filter)
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM production_line_day_plan d"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, selectDayPlan+where+" ORDER BY d.plan_date DESC,d.create_time DESC,d.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []DayPlan{}
	for rows.Next() {
		var item DayPlan
		if err := rows.Scan(&item.ID, &item.Name, &item.Code, &item.ProductionLine, &item.PlanDate, &item.ProductionPlanID, &item.ProductionPlanName, &item.Quantity, &item.CompletedQuantity, &item.CompletionRate, &item.Status, &item.ManagerID, &item.ManagerName, &item.Description, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		item.StatusDisplay = statusDisplay(item.Status)
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (DayPlan, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO production_line_day_plan(name,code,production_line,plan_date,production_plan_id,quantity,completed_quantity,status,manager_id,description,creator_id,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.ProductionLine, input.PlanDate, input.ProductionPlanID, input.Quantity, input.CompletedQuantity, input.Status, nullableID(input.ManagerID), input.Description, userID)
	if err != nil {
		return DayPlan{}, err
	}
	id, err := result.LastInsertId()
	return DayPlan{ID: id}, err
}
func (s MySQLStore) Update(ctx context.Context, _ int64, id int64, input Input) error {
	result, err := s.db.ExecContext(ctx, "UPDATE production_line_day_plan SET name=?,code=?,production_line=?,plan_date=?,production_plan_id=?,quantity=?,completed_quantity=?,status=?,manager_id=?,description=?,update_time=NOW(6) WHERE id=?", input.Name, input.Code, input.ProductionLine, input.PlanDate, input.ProductionPlanID, input.Quantity, input.CompletedQuantity, input.Status, nullableID(input.ManagerID), input.Description, id)
	return affected(result, err)
}
func (s MySQLStore) Delete(ctx context.Context, _ int64, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_line_day_plan WHERE id=?", id)
	return affected(result, err)
}
func (s MySQLStore) Transition(ctx context.Context, _ int64, id int64, action string) error {
	state, ok := map[string]struct {
		to   int
		from []int
	}{"review": {2, []int{1}}, "start": {3, []int{2}}, "complete": {4, []int{3}}, "cancel": {5, []int{1, 2, 3}}}[action]
	if !ok {
		return ErrInvalidStatus
	}
	query := "UPDATE production_line_day_plan SET status=?,update_time=NOW(6)"
	args := []any{state.to}
	if action == "complete" {
		query += ",completed_quantity=quantity"
	}
	query += " WHERE id=? AND status IN ("
	args = append(args, id)
	for index, value := range state.from {
		if index > 0 {
			query += ","
		}
		query += "?"
		args = append(args, value)
	}
	query += ")"
	return affected(s.db.ExecContext(ctx, query, args...))
}
func scope(filter Filter) (string, []any) {
	where, args := " WHERE 1=1", []any{}
	if filter.Status > 0 {
		where += " AND d.status=?"
		args = append(args, filter.Status)
	}
	if filter.ProductionPlanID > 0 {
		where += " AND d.production_plan_id=?"
		args = append(args, filter.ProductionPlanID)
	}
	if filter.Search != "" {
		value := "%" + filter.Search + "%"
		where += " AND (d.name LIKE ? OR d.code LIKE ? OR d.production_line LIKE ? OR p.name LIKE ? OR p.code LIKE ?)"
		args = append(args, value, value, value, value, value)
	}
	return where, args
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func affected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func statusDisplay(value int) string {
	return map[int]string{1: "待审核", 2: "已审核", 3: "执行中", 4: "已完成", 5: "已取消"}[value]
}

const selectDayPlan = `SELECT d.id,d.name,d.code,d.production_line,DATE_FORMAT(d.plan_date,'%Y-%m-%d'),d.production_plan_id,p.name,CAST(d.quantity AS CHAR),CAST(d.completed_quantity AS CHAR),CASE WHEN d.quantity>0 THEN ROUND(d.completed_quantity/d.quantity*100,2) ELSE 0 END,d.status,COALESCE(d.manager_id,0),COALESCE(NULLIF(admin.name,''),admin.username,''),d.description,DATE_FORMAT(d.create_time,'%Y-%m-%d %H:%i') FROM production_line_day_plan d JOIN production_plan p ON p.id=d.production_plan_id LEFT JOIN mimu_admin admin ON admin.id=d.manager_id`

var _ Store = MySQLStore{}
