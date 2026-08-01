package productionmaterialconfirmation

import (
	"context"
	"database/sql"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListConfirmations(ctx context.Context) ([]Confirmation, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT c.id,c.production_plan_id,COALESCE(p.name,''),c.material_issue_id,COALESCE(i.code,''),c.confirmed_quantity,COALESCE(c.confirmed_by,0),DATE_FORMAT(c.confirm_time,'%Y-%m-%dT%H:%i:%sZ'),c.remarks FROM production_order_material_confirmation c JOIN production_plan p ON p.id=c.production_plan_id JOIN production_material_issue i ON i.id=c.material_issue_id ORDER BY c.confirm_time DESC,c.id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Confirmation{}
	for rows.Next() {
		var value Confirmation
		if err = rows.Scan(&value.ID, &value.ProductionPlanID, &value.ProductionPlanName, &value.MaterialIssueID, &value.MaterialIssueCode, &value.ConfirmedQuantity, &value.ConfirmedBy, &value.ConfirmTime, &value.Remarks); err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}
func (s MySQLStore) CreateConfirmation(ctx context.Context, v ConfirmationInput) (int64, error) {
	return s.saveConfirmation(ctx, 0, v)
}
func (s MySQLStore) UpdateConfirmation(ctx context.Context, id int64, v ConfirmationInput) error {
	_, err := s.saveConfirmation(ctx, id, v)
	return err
}
func (s MySQLStore) saveConfirmation(ctx context.Context, id int64, v ConfirmationInput) (int64, error) {
	when := nullableTime(v.ConfirmTime)
	if id == 0 {
		result, err := s.db.ExecContext(ctx, "INSERT INTO production_order_material_confirmation(production_plan_id,material_issue_id,confirmed_quantity,confirmed_by,confirm_time,remarks) VALUES(?,?,?,?,COALESCE(?,NOW(6)),?)", v.ProductionPlanID, v.MaterialIssueID, v.ConfirmedQuantity, nullableID(v.ConfirmedBy), when, v.Remarks)
		if err != nil {
			return 0, err
		}
		return result.LastInsertId()
	}
	result, err := s.db.ExecContext(ctx, "UPDATE production_order_material_confirmation SET production_plan_id=?,material_issue_id=?,confirmed_quantity=?,confirmed_by=?,confirm_time=COALESCE(?,confirm_time),remarks=? WHERE id=?", v.ProductionPlanID, v.MaterialIssueID, v.ConfirmedQuantity, nullableID(v.ConfirmedBy), when, v.Remarks, id)
	if err != nil {
		return id, err
	}
	return id, changed(result)
}
func (s MySQLStore) DeleteConfirmation(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_order_material_confirmation WHERE id=?", id)
	if err != nil {
		return err
	}
	return changed(result)
}

func (s MySQLStore) ListConsumptions(ctx context.Context) ([]Consumption, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT c.id,c.production_task_id,COALESCE(t.code,''),c.resource_type,c.resource_name,c.consumed_quantity,c.unit,c.cost,DATE_FORMAT(c.consumption_time,'%Y-%m-%dT%H:%i:%sZ'),COALESCE(c.created_by,0) FROM production_resource_consumption c JOIN production_task t ON t.id=c.production_task_id ORDER BY c.consumption_time DESC,c.id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Consumption{}
	for rows.Next() {
		var value Consumption
		if err = rows.Scan(&value.ID, &value.ProductionTaskID, &value.ProductionTaskCode, &value.ResourceType, &value.ResourceName, &value.ConsumedQuantity, &value.Unit, &value.Cost, &value.ConsumptionTime, &value.CreatedBy); err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}
func (s MySQLStore) CreateConsumption(ctx context.Context, v ConsumptionInput) (int64, error) {
	return s.saveConsumption(ctx, 0, v)
}
func (s MySQLStore) UpdateConsumption(ctx context.Context, id int64, v ConsumptionInput) error {
	_, err := s.saveConsumption(ctx, id, v)
	return err
}
func (s MySQLStore) saveConsumption(ctx context.Context, id int64, v ConsumptionInput) (int64, error) {
	when := nullableTime(v.ConsumptionTime)
	if id == 0 {
		result, err := s.db.ExecContext(ctx, "INSERT INTO production_resource_consumption(production_task_id,resource_type,resource_name,consumed_quantity,unit,cost,consumption_time,created_by) VALUES(?,?,?,?,?,?,COALESCE(?,NOW(6)),?)", v.ProductionTaskID, v.ResourceType, v.ResourceName, v.ConsumedQuantity, v.Unit, v.Cost, when, nullableID(v.CreatedBy))
		if err != nil {
			return 0, err
		}
		return result.LastInsertId()
	}
	result, err := s.db.ExecContext(ctx, "UPDATE production_resource_consumption SET production_task_id=?,resource_type=?,resource_name=?,consumed_quantity=?,unit=?,cost=?,consumption_time=COALESCE(?,consumption_time),created_by=? WHERE id=?", v.ProductionTaskID, v.ResourceType, v.ResourceName, v.ConsumedQuantity, v.Unit, v.Cost, when, nullableID(v.CreatedBy), id)
	if err != nil {
		return id, err
	}
	return id, changed(result)
}
func (s MySQLStore) DeleteConsumption(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_resource_consumption WHERE id=?", id)
	if err != nil {
		return err
	}
	return changed(result)
}

func nullableID(id int64) any {
	if id > 0 {
		return id
	}
	return nil
}
func nullableTime(value string) any {
	value = strings.TrimSpace(value)
	if value == "" {
		return nil
	}
	parsed, err := time.Parse(time.RFC3339, value)
	if err != nil {
		return nil
	}
	return parsed
}
func changed(result sql.Result) error {
	count, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
