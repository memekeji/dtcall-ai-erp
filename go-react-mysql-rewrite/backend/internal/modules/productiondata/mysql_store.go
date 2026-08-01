package productiondata

import (
	"context"
	"database/sql"
	"fmt"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) ListCollections(ctx context.Context) ([]Collection, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT c.id,c.task_id,t.code,c.equipment_id,e.name,c.parameter_name,c.parameter_value,c.unit,c.standard_min,c.standard_max,c.is_normal,DATE_FORMAT(c.collect_time,'%Y-%m-%dT%H:%i:%sZ') FROM production_data_collection c JOIN production_task t ON t.id=c.task_id JOIN production_equipment e ON e.id=c.equipment_id ORDER BY c.collect_time DESC,c.id DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Collection{}
	for rows.Next() {
		var value Collection
		if err := rows.Scan(&value.ID, &value.TaskID, &value.TaskCode, &value.EquipmentID, &value.EquipmentName, &value.ParameterName, &value.ParameterValue, &value.Unit, &value.StandardMin, &value.StandardMax, &value.IsNormal, &value.CollectTime); err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}
func (s MySQLStore) CreateCollection(ctx context.Context, v CollectionInput) (int64, error) {
	result, err := s.db.ExecContext(ctx, `INSERT INTO production_data_collection(task_id,equipment_id,parameter_name,parameter_value,unit,standard_min,standard_max,is_normal,collect_time,create_time) VALUES(?,?,?,?,?,?,?,?,COALESCE(NULLIF(?,''),NOW(6)),NOW(6))`, v.TaskID, v.EquipmentID, v.ParameterName, v.ParameterValue, v.Unit, v.StandardMin, v.StandardMax, v.IsNormal, v.CollectTime)
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}
func (s MySQLStore) UpdateCollection(ctx context.Context, id int64, v CollectionInput) error {
	result, err := s.db.ExecContext(ctx, `UPDATE production_data_collection SET task_id=?,equipment_id=?,parameter_name=?,parameter_value=?,unit=?,standard_min=?,standard_max=?,is_normal=?,collect_time=COALESCE(NULLIF(?,''),NOW(6)) WHERE id=?`, v.TaskID, v.EquipmentID, v.ParameterName, v.ParameterValue, v.Unit, v.StandardMin, v.StandardMax, v.IsNormal, v.CollectTime, id)
	return affected(result, err)
}
func (s MySQLStore) DeleteCollection(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_data_collection WHERE id=?", id)
	return affected(result, err)
}
func (s MySQLStore) ListSOPs(ctx context.Context) ([]SOP, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT s.id,s.name,s.code,s.procedure_id,p.name,s.version,s.content,s.safety_requirements,s.quality_standards,s.tools_required,s.file_path,s.status,DATE_FORMAT(s.create_time,'%Y-%m-%d %H:%i') FROM production_sop s JOIN production_procedure p ON p.id=s.procedure_id ORDER BY s.create_time DESC,s.id DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []SOP{}
	for rows.Next() {
		var value SOP
		if err := rows.Scan(&value.ID, &value.Name, &value.Code, &value.ProcedureID, &value.ProcedureName, &value.Version, &value.Content, &value.SafetyRequirements, &value.QualityStandards, &value.ToolsRequired, &value.FilePath, &value.Status, &value.CreateTime); err != nil {
			return nil, err
		}
		values = append(values, value)
	}
	return values, rows.Err()
}
func (s MySQLStore) CreateSOP(ctx context.Context, v SOPInput) (int64, error) {
	result, err := s.db.ExecContext(ctx, `INSERT INTO production_sop(name,code,procedure_id,version,content,safety_requirements,quality_standards,tools_required,file_path,status,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))`, v.Name, v.Code, v.ProcedureID, v.Version, v.Content, v.SafetyRequirements, v.QualityStandards, v.ToolsRequired, v.FilePath, v.Status)
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}
func (s MySQLStore) UpdateSOP(ctx context.Context, id int64, v SOPInput) error {
	result, err := s.db.ExecContext(ctx, `UPDATE production_sop SET name=?,code=?,procedure_id=?,version=?,content=?,safety_requirements=?,quality_standards=?,tools_required=?,file_path=?,status=?,update_time=NOW(6) WHERE id=?`, v.Name, v.Code, v.ProcedureID, v.Version, v.Content, v.SafetyRequirements, v.QualityStandards, v.ToolsRequired, v.FilePath, v.Status, id)
	return affected(result, err)
}
func (s MySQLStore) DeleteSOP(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_sop WHERE id=?", id)
	return affected(result, err)
}
func (s MySQLStore) CopySOP(ctx context.Context, id int64) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	var v SOP
	err = tx.QueryRowContext(ctx, `SELECT name,code,procedure_id,version,content,safety_requirements,quality_standards,tools_required,file_path,status FROM production_sop WHERE id=?`, id).Scan(&v.Name, &v.Code, &v.ProcedureID, &v.Version, &v.Content, &v.SafetyRequirements, &v.QualityStandards, &v.ToolsRequired, &v.FilePath, &v.Status)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	base := fmt.Sprintf("%s-COPY", v.Code)
	var count int
	if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM production_sop WHERE code LIKE ?", base+"%").Scan(&count); err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	v.Code = fmt.Sprintf("%s-%d", base, count+1)
	v.Name += "-副本"
	result, err := tx.ExecContext(ctx, `INSERT INTO production_sop(name,code,procedure_id,version,content,safety_requirements,quality_standards,tools_required,file_path,status,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))`, v.Name, v.Code, v.ProcedureID, v.Version, v.Content, v.SafetyRequirements, v.QualityStandards, v.ToolsRequired, v.FilePath, false)
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	copied, err := result.LastInsertId()
	if err != nil {
		_ = tx.Rollback()
		return 0, err
	}
	return copied, tx.Commit()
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

var _ Store = MySQLStore{}
