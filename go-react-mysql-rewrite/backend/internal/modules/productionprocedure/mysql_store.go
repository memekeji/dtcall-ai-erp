package productionprocedure

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context) ([]Procedure, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,description,standard_time,cost_per_hour,COALESCE(department_id,0),sort,status FROM production_procedure ORDER BY sort,id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Procedure{}
	for rows.Next() {
		var item Procedure
		if err := rows.Scan(&item.ID, &item.Name, &item.Code, &item.Description, &item.StandardTime, &item.CostPerHour, &item.DepartmentID, &item.Sort, &item.Status); err != nil {
			return nil, err
		}
		values = append(values, item)
	}
	return values, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO production_procedure (name,code,description,standard_time,cost_per_hour,department_id,sort,status,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.Description, input.StandardTime, input.CostPerHour, optionalID(input.DepartmentID), input.Sort, input.Status)
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}
func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	result, err := s.db.ExecContext(ctx, "UPDATE production_procedure SET name=?,code=?,description=?,standard_time=?,cost_per_hour=?,department_id=?,sort=?,status=?,update_time=NOW(6) WHERE id=?", input.Name, input.Code, input.Description, input.StandardTime, input.CostPerHour, optionalID(input.DepartmentID), input.Sort, input.Status, id)
	return changed(result, err)
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM production_procedure WHERE id=?", id)
	return changed(result, err)
}
func optionalID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func changed(result sql.Result, err error) error {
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
