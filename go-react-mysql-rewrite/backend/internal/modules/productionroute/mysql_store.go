package productionroute

import (
	"context"
	"database/sql"
	"fmt"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListProcedureSets(ctx context.Context) ([]ProcedureSet, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,description,total_time,total_cost,status FROM production_procedure_set ORDER BY id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []ProcedureSet{}
	for rows.Next() {
		var value ProcedureSet
		if err := rows.Scan(&value.ID, &value.Name, &value.Code, &value.Description, &value.TotalTime, &value.TotalCost, &value.Status); err != nil {
			return nil, err
		}
		if value.Items, err = s.procedureSetItems(ctx, value.ID); err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}
func (s MySQLStore) procedureSetItems(ctx context.Context, id int64) ([]ProcedureItem, error) {
	return s.items(ctx, "SELECT i.id,i.procedure_id,p.name,p.code,i.sequence,i.estimated_time,'','','',0 FROM production_procedure_set_item i JOIN production_procedure p ON p.id=i.procedure_id WHERE i.procedure_set_id=? ORDER BY i.sequence,i.id", id)
}
func (s MySQLStore) CreateProcedureSet(ctx context.Context, input ProcedureSetInput) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	time, cost, err := s.setTotals(ctx, tx, input.Items)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO production_procedure_set(name,code,description,total_time,total_cost,status,create_time,update_time) VALUES(?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.Description, time, cost, input.Status)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	id, err := result.LastInsertId()
	if err == nil {
		err = s.replaceSetItems(ctx, tx, id, input.Items)
	}
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	return id, tx.Commit()
}
func (s MySQLStore) UpdateProcedureSet(ctx context.Context, id int64, input ProcedureSetInput) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	time, cost, err := s.setTotals(ctx, tx, input.Items)
	if err == nil {
		var result sql.Result
		result, err = tx.ExecContext(ctx, "UPDATE production_procedure_set SET name=?,code=?,description=?,total_time=?,total_cost=?,status=?,update_time=NOW(6) WHERE id=?", input.Name, input.Code, input.Description, time, cost, input.Status, id)
		if err == nil {
			err = changed(result)
		}
	}
	if err == nil {
		err = s.replaceSetItems(ctx, tx, id, input.Items)
	}
	if err != nil {
		_ = tx.Rollback()
		return err
	}
	return tx.Commit()
}
func (s MySQLStore) DeleteProcedureSet(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_procedure_set WHERE id=?", id)
	if err != nil {
		return err
	}
	return changed(result)
}

func (s MySQLStore) ListProcessRoutes(ctx context.Context) ([]ProcessRoute, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,description,COALESCE(product_id,0),total_time,total_cost,status,version,COALESCE(DATE_FORMAT(effective_date,'%Y-%m-%d'),''),COALESCE(DATE_FORMAT(expiry_date,'%Y-%m-%d'),'') FROM production_process_route ORDER BY id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []ProcessRoute{}
	for rows.Next() {
		var value ProcessRoute
		if err := rows.Scan(&value.ID, &value.Name, &value.Code, &value.Description, &value.ProductID, &value.TotalTime, &value.TotalCost, &value.Status, &value.Version, &value.EffectiveDate, &value.ExpiryDate); err != nil {
			return nil, err
		}
		if value.Items, err = s.processRouteItems(ctx, value.ID); err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}
func (s MySQLStore) processRouteItems(ctx context.Context, id int64) ([]ProcedureItem, error) {
	return s.items(ctx, "SELECT i.id,i.procedure_id,p.name,p.code,i.sequence,i.estimated_time,i.workstation,i.work_instruction,i.quality_check_points,i.cycle_time FROM production_process_route_item i JOIN production_procedure p ON p.id=i.procedure_id WHERE i.process_route_id=? ORDER BY i.sequence,i.id", id)
}
func (s MySQLStore) items(ctx context.Context, query string, id int64) ([]ProcedureItem, error) {
	rows, err := s.db.QueryContext(ctx, query, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []ProcedureItem{}
	for rows.Next() {
		var value ProcedureItem
		if err := rows.Scan(&value.ID, &value.ProcedureID, &value.ProcedureName, &value.ProcedureCode, &value.Sequence, &value.EstimatedTime, &value.Workstation, &value.WorkInstruction, &value.QualityCheckPoints, &value.CycleTime); err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}
func (s MySQLStore) CreateProcessRoute(ctx context.Context, input ProcessRouteInput) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	time, cost, err := s.setTotals(ctx, tx, input.Items)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO production_process_route(name,code,description,product_id,total_time,total_cost,status,version,effective_date,expiry_date,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.Description, optionalID(input.ProductID), time, cost, input.Status, input.Version, optionalDate(input.EffectiveDate), optionalDate(input.ExpiryDate))
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	id, err := result.LastInsertId()
	if err == nil {
		err = s.replaceRouteItems(ctx, tx, id, input.Items)
	}
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	return id, tx.Commit()
}
func (s MySQLStore) UpdateProcessRoute(ctx context.Context, id int64, input ProcessRouteInput) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	time, cost, err := s.setTotals(ctx, tx, input.Items)
	if err == nil {
		var result sql.Result
		result, err = tx.ExecContext(ctx, "UPDATE production_process_route SET name=?,code=?,description=?,product_id=?,total_time=?,total_cost=?,status=?,version=?,effective_date=?,expiry_date=?,update_time=NOW(6) WHERE id=?", input.Name, input.Code, input.Description, optionalID(input.ProductID), time, cost, input.Status, input.Version, optionalDate(input.EffectiveDate), optionalDate(input.ExpiryDate), id)
		if err == nil {
			err = changed(result)
		}
	}
	if err == nil {
		err = s.replaceRouteItems(ctx, tx, id, input.Items)
	}
	if err != nil {
		_ = tx.Rollback()
		return err
	}
	return tx.Commit()
}
func (s MySQLStore) DeleteProcessRoute(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_process_route WHERE id=?", id)
	if err != nil {
		return err
	}
	return changed(result)
}
func (s MySQLStore) AuditProcessRoute(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE production_process_route SET status=2,update_time=NOW(6) WHERE id=? AND status=1", id)
	if err != nil {
		return err
	}
	return changed(result)
}
func (s MySQLStore) CopyProcessRoute(ctx context.Context, id int64) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	var value ProcessRoute
	err = tx.QueryRowContext(ctx, "SELECT name,code,description,COALESCE(product_id,0),version,COALESCE(DATE_FORMAT(effective_date,'%Y-%m-%d'),''),COALESCE(DATE_FORMAT(expiry_date,'%Y-%m-%d'),'') FROM production_process_route WHERE id=?", id).Scan(&value.Name, &value.Code, &value.Description, &value.ProductID, &value.Version, &value.EffectiveDate, &value.ExpiryDate)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	value.Items, err = s.processRouteItems(ctx, id)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	time, cost, err := s.setTotals(ctx, tx, value.Items)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	value.Code = fmt.Sprintf("%s-COPY-%d", value.Code, id)
	var copies int
	if err := tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM production_process_route WHERE code LIKE ?", value.Code+"-%").Scan(&copies); err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	value.Code = fmt.Sprintf("%s-%d", value.Code, copies+1)
	value.Name += "-副本"
	result, err := tx.ExecContext(ctx, "INSERT INTO production_process_route(name,code,description,product_id,total_time,total_cost,status,version,effective_date,expiry_date,create_time,update_time) VALUES(?,?,?,?,?,?,1,?,?,?,NOW(6),NOW(6))", value.Name, value.Code, value.Description, optionalID(value.ProductID), time, cost, value.Version, optionalDate(value.EffectiveDate), optionalDate(value.ExpiryDate))
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	copied, err := result.LastInsertId()
	if err == nil {
		err = s.replaceRouteItems(ctx, tx, copied, value.Items)
	}
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	return copied, tx.Commit()
}
func (s MySQLStore) setTotals(ctx context.Context, tx *sql.Tx, items []ProcedureItem) (float64, float64, error) {
	totalTime, totalCost := 0.0, 0.0
	for _, item := range items {
		var hourly float64
		if err := tx.QueryRowContext(ctx, "SELECT cost_per_hour FROM production_procedure WHERE id=?", item.ProcedureID).Scan(&hourly); err != nil {
			return 0, 0, err
		}
		totalTime += item.EstimatedTime
		totalCost += item.EstimatedTime * hourly
	}
	return totalTime, totalCost, nil
}
func (s MySQLStore) replaceSetItems(ctx context.Context, tx *sql.Tx, id int64, items []ProcedureItem) error {
	if _, err := tx.ExecContext(ctx, "DELETE FROM production_procedure_set_item WHERE procedure_set_id=?", id); err != nil {
		return err
	}
	for _, item := range items {
		if _, err := tx.ExecContext(ctx, "INSERT INTO production_procedure_set_item(procedure_set_id,procedure_id,sequence,estimated_time) VALUES(?,?,?,?)", id, item.ProcedureID, item.Sequence, item.EstimatedTime); err != nil {
			return err
		}
	}
	return nil
}
func (s MySQLStore) replaceRouteItems(ctx context.Context, tx *sql.Tx, id int64, items []ProcedureItem) error {
	if _, err := tx.ExecContext(ctx, "DELETE FROM production_process_route_item WHERE process_route_id=?", id); err != nil {
		return err
	}
	for _, item := range items {
		if _, err := tx.ExecContext(ctx, "INSERT INTO production_process_route_item(process_route_id,procedure_id,sequence,estimated_time,workstation,work_instruction,quality_check_points,cycle_time) VALUES(?,?,?,?,?,?,?,?)", id, item.ProcedureID, item.Sequence, item.EstimatedTime, item.Workstation, item.WorkInstruction, item.QualityCheckPoints, item.CycleTime); err != nil {
			return err
		}
	}
	return nil
}
func optionalID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func optionalDate(value string) any {
	if value == "" {
		return nil
	}
	return value
}
func changed(result sql.Result) error {
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
